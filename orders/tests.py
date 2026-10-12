import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from unittest.mock import Mock

from escrow.models import Escrow
from orders.models import Order
from payments.models import Payment, PaymentEvent
from payments.services import mark_payment_verified
from sellers.models import Advert, Shop


User = get_user_model()


class OrderPaymentFlowTests(TestCase):
	def setUp(self):
		self.buyer = User.objects.create_user(username='order-buyer', password='password')
		self.seller = User.objects.create_user(username='order-seller', password='password')
		shop = Shop.objects.create(seller=self.seller, shop_name='Order Shop')
		advert = Advert.objects.create(shop=shop, seller=self.seller, title='Tool', price=Decimal('250.00'))
		self.order = Order.objects.create(
			buyer=self.buyer,
			seller=self.seller,
			advert=advert,
			amount=Decimal('250.00'),
		)

	def create_mpesa_payment(self):
		return Payment.objects.create(
			user=self.buyer,
			order=self.order,
			gateway=Payment.PAYMENT_GATEWAY_MPESA,
			amount=self.order.amount,
			currency='KES',
			provider_response={'checkout_request_id': 'ws_CO_123'},
		)

	def callback_payload(self, result_code=0):
		return {
			'Body': {
				'stkCallback': {
					'ResultCode': result_code,
					'CheckoutRequestID': 'ws_CO_123',
					'CallbackMetadata': {
						'Item': [
							{'Name': 'Amount', 'Value': 250},
							{'Name': 'MpesaReceiptNumber', 'Value': 'QAB123XYZ'},
						],
					},
				},
			},
		}

	@patch('orders.mpesa.verify_stk_push', return_value={'success': True, 'paid': True})
	def test_verified_mpesa_callback_funds_escrow_once_without_release(self, mock_verify):
		payment = self.create_mpesa_payment()
		payload = json.dumps(self.callback_payload())

		first = self.client.post(reverse('mpesa_callback'), payload, content_type='application/json')
		second = self.client.post(reverse('mpesa_callback'), payload, content_type='application/json')

		self.assertEqual(first.status_code, 200)
		self.assertEqual(second.status_code, 200)
		mock_verify.assert_called()
		payment.refresh_from_db()
		self.order.refresh_from_db()
		escrow = Escrow.objects.get(order=self.order)
		self.assertEqual(payment.status, Payment.STATUS_VERIFIED)
		self.assertTrue(self.order.funds_held)
		self.assertEqual(escrow.status, Escrow.Status.FUNDED)
		self.assertIsNone(escrow.released_at)
		self.assertEqual(PaymentEvent.objects.filter(payment=payment, event_type='payment_verified').count(), 1)
		self.assertEqual(escrow.transactions.filter(event_type='escrow_funded').count(), 1)

	@patch('orders.mpesa.verify_stk_push', return_value={'success': True, 'paid': False})
	def test_unverified_mpesa_callback_does_not_fund_escrow(self, mock_verify):
		self.create_mpesa_payment()
		response = self.client.post(
			reverse('mpesa_callback'),
			json.dumps(self.callback_payload()),
			content_type='application/json',
		)

		self.assertEqual(response.status_code, 503)
		self.assertFalse(Escrow.objects.filter(order=self.order).exists())
		self.order.refresh_from_db()
		self.assertFalse(self.order.funds_held)

	@override_settings(PESAPAL_CALLBACK_URL='https://shop.example/payments/webhooks/pesapal/')
	@patch('orders.views.start_payment')
	def test_pesapal_checkout_returns_provider_redirect(self, mock_start_payment):
		self.client.force_login(self.buyer)

		def start(payment, callback_url):
			response = {'redirect_url': 'https://checkout.pesapal.com/session'}
			payment.provider_response = response
			payment.save(update_fields=['provider_response', 'updated_at'])
			return response

		mock_start_payment.side_effect = start
		response = self.client.post(
			reverse('initiate_payment', args=[self.order.pk]),
			{'gateway': Payment.PAYMENT_GATEWAY_PESAPAL},
		)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.json()['redirect_url'], 'https://checkout.pesapal.com/session')
		payment = Payment.objects.get(order=self.order, gateway=Payment.PAYMENT_GATEWAY_PESAPAL)
		self.assertEqual(payment.currency, 'KES')
		self.assertEqual(payment.amount, self.order.amount)
		mock_start_payment.assert_called_once()

	@override_settings(ESCROW_PAYOUT_MODE='disabled')
	def test_both_parties_must_act_and_unconfigured_payout_stays_held(self):
		payment = Payment.objects.create(
			user=self.buyer,
			order=self.order,
			gateway=Payment.PAYMENT_GATEWAY_PESAPAL,
			amount=self.order.amount,
			currency='KES',
		)
		mark_payment_verified(payment, {
			'status': 'completed',
			'merchant_reference': str(payment.provider_reference),
			'amount': str(self.order.amount),
			'currency': 'KES',
		})
		self.client.force_login(self.buyer)
		premature_response = self.client.post(reverse('complete_order', args=[self.order.pk]))
		self.assertEqual(premature_response.status_code, 400)

		self.client.force_login(self.seller)
		accepted = self.client.post(reverse('accept_order', args=[self.order.pk]))
		self.assertEqual(accepted.status_code, 302)
		fulfilled = self.client.post(reverse('fulfill_order', args=[self.order.pk]))
		self.assertEqual(fulfilled.status_code, 302)
		escrow = Escrow.objects.get(order=self.order)

		self.client.force_login(self.buyer)
		response = self.client.post(reverse('complete_order', args=[self.order.pk]))

		self.assertEqual(response.status_code, 302)
		escrow.refresh_from_db()
		self.order.refresh_from_db()
		self.assertEqual(escrow.status, Escrow.Status.RELEASE_REQUESTED)
		self.assertIsNone(escrow.released_at)
		self.assertFalse(self.order.funds_released)

	def test_failed_mpesa_callback_does_not_verify_or_fund_payment(self):
		payment = self.create_mpesa_payment()
		response = self.client.post(
			reverse('mpesa_callback'),
			json.dumps(self.callback_payload(result_code=2)),
			content_type='application/json',
		)

		self.assertEqual(response.status_code, 200)
		payment.refresh_from_db()
		self.order.refresh_from_db()
		self.assertEqual(payment.status, Payment.STATUS_FAILED)
		self.assertFalse(self.order.funds_held)
		self.assertFalse(Escrow.objects.filter(order=self.order).exists())


class MpesaGatewayTests(TestCase):
	@override_settings(
		MPESA_ENVIRONMENT='sandbox',
		MPESA_CONSUMER_KEY='key',
		MPESA_CONSUMER_SECRET='secret',
		MPESA_SHORTCODE='174379',
		MPESA_PASSKEY='passkey',
		MPESA_CALLBACK_URL='https://shop.example/orders/mpesa/callback/',
	)
	@patch('orders.mpesa.requests.get')
	@patch('orders.mpesa.requests.post')
	def test_stk_push_uses_sandbox_and_configured_https_callback(self, mock_post, mock_get):
		token_response = Mock()
		token_response.json.return_value = {'access_token': 'test-token'}
		token_response.raise_for_status.return_value = None
		push_response = Mock()
		push_response.json.return_value = {'ResponseCode': '0', 'CheckoutRequestID': 'ws_CO_456'}
		push_response.raise_for_status.return_value = None
		mock_get.return_value = token_response
		mock_post.return_value = push_response

		from orders.mpesa import stk_push
		result = stk_push('0712345678', 250, 'JUKA-PAYMENT', 'Order #1')

		self.assertTrue(result['success'])
		self.assertEqual(result['checkout_request_id'], 'ws_CO_456')
		self.assertIn('https://sandbox.safaricom.co.ke/oauth/', mock_get.call_args.args[0])
		request_payload = mock_post.call_args.kwargs['json']
		self.assertEqual(request_payload['PhoneNumber'], '254712345678')
		self.assertEqual(request_payload['CallBackURL'], 'https://shop.example/orders/mpesa/callback/')
		self.assertEqual(request_payload['Amount'], 250)
		self.assertIn('/mpesa/stkpush/v1/processrequest', mock_post.call_args.args[0])

	@override_settings(
		MPESA_ENVIRONMENT='sandbox',
		MPESA_CONSUMER_KEY='key',
		MPESA_CONSUMER_SECRET='secret',
		MPESA_SHORTCODE='174379',
		MPESA_PASSKEY='passkey',
	)
	@patch('orders.mpesa.requests.get')
	@patch('orders.mpesa.requests.post')
	def test_stk_query_confirms_success_server_side(self, mock_post, mock_get):
		token_response = Mock()
		token_response.json.return_value = {'access_token': 'test-token'}
		token_response.raise_for_status.return_value = None
		query_response = Mock()
		query_response.json.return_value = {'ResultCode': '0', 'ResultDesc': 'The service request is processed successfully.'}
		query_response.raise_for_status.return_value = None
		mock_get.return_value = token_response
		mock_post.return_value = query_response

		from orders.mpesa import verify_stk_push
		result = verify_stk_push('ws_CO_456')

		self.assertTrue(result['paid'])
		self.assertIn('/mpesa/stkpushquery/v1/query', mock_post.call_args.args[0])
		self.assertEqual(mock_post.call_args.kwargs['json']['CheckoutRequestID'], 'ws_CO_456')

# Create your tests here.
