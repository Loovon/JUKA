from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from escrow.models import Escrow, EscrowTransaction
from orders.models import Order
from sellers.models import Advert, Shop
from .models import Payment, PaymentEvent
from .services import PaymentVerificationError, mark_payment_verified

User = get_user_model()


class PaymentVerificationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.buyer = User.objects.create_user(username='buyer', password='password')
        self.seller = User.objects.create_user(username='seller', password='password')
        shop = Shop.objects.create(seller=self.seller, shop_name='Seller Shop')
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Drill', price=Decimal('250.00'))
        self.order = Order.objects.create(
            buyer=self.buyer,
            seller=self.seller,
            advert=advert,
            amount=Decimal('250.00'),
            buyer_notes='Please deliver soon.',
        )
        self.payment = Payment.objects.create(
            user=self.buyer,
            order=self.order,
            amount=Decimal('250.00'),
            currency='KES',
            gateway=Payment.PAYMENT_GATEWAY_PESAPAL,
        )

    def verified_payload(self, **overrides):
        payload = {
            'status': 'completed',
            'merchant_reference': str(self.payment.provider_reference),
            'amount': '250.00',
            'currency': 'KES',
            'OrderTrackingId': 'tracking-123',
        }
        payload.update(overrides)
        return payload

    @patch('payments.services.get_gateway')
    def test_successful_verification_funds_escrow_once(self, mock_get_gateway):
        mock_get_gateway.return_value.verify_transaction.return_value = self.verified_payload()
        payment = mark_payment_verified(self.payment, self.verified_payload())
        escrow = Escrow.objects.get(order=self.order)
        self.order.refresh_from_db()

        self.assertEqual(payment.status, Payment.STATUS_VERIFIED)
        self.assertEqual(self.order.status, 'accepted')
        self.assertEqual(escrow.amount, Decimal('250.00'))
        self.assertEqual(escrow.currency, 'KES')
        self.assertEqual(escrow.status, Escrow.Status.FUNDED)
        self.assertEqual(PaymentEvent.objects.filter(payment=self.payment).count(), 1)

        mark_payment_verified(self.payment, self.verified_payload())
        self.assertEqual(Escrow.objects.filter(order=self.order).count(), 1)

    @patch('payments.services.get_gateway')
    def test_failed_and_invalid_verification_do_not_fund_escrow(self, mock_get_gateway):
        mock_get_gateway.return_value.verify_transaction.return_value = self.verified_payload(status='failed')
        with self.assertRaises(PaymentVerificationError):
            mark_payment_verified(self.payment, self.verified_payload(status='failed'))
        self.assertFalse(Escrow.objects.filter(order=self.order).exists())

        with self.assertRaises(PaymentVerificationError):
            mark_payment_verified(self.payment, self.verified_payload(status='reversed'))
        self.assertFalse(Escrow.objects.filter(order=self.order).exists())

        with self.assertRaises(PaymentVerificationError):
            mark_payment_verified(self.payment, self.verified_payload(merchant_reference='wrong-ref'))
        self.assertFalse(Escrow.objects.filter(order=self.order).exists())

    def test_amount_mismatch_does_not_verify_payment_or_fund_escrow(self):
        with self.assertRaises(PaymentVerificationError):
            mark_payment_verified(self.payment, self.verified_payload(amount='250.01'))

        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.STATUS_PENDING)
        self.assertFalse(self.order.funds_held)
        self.assertFalse(Escrow.objects.filter(order=self.order).exists())

    @patch('payments.views.get_gateway')
    def test_repeated_pesapal_callbacks_verify_and_fund_only_once(self, mock_get_gateway):
        mock_get_gateway.return_value.verify_transaction.return_value = self.verified_payload()
        callback_url = reverse('pesapal_callback')
        callback_data = {
            'OrderTrackingId': 'tracking-123',
            'OrderMerchantReference': str(self.payment.provider_reference),
        }

        first_response = Client().get(callback_url, callback_data)
        second_response = Client().get(callback_url, callback_data)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(mock_get_gateway.return_value.verify_transaction.call_count, 2)
        mock_get_gateway.return_value.verify_transaction.assert_called_with('tracking-123')
        self.assertEqual(PaymentEvent.objects.filter(payment=self.payment, event_type='payment_verified').count(), 1)
        escrow = Escrow.objects.get(order=self.order)
        self.assertEqual(escrow.status, Escrow.Status.FUNDED)
        self.assertIsNone(escrow.released_at)
        self.assertEqual(escrow.transactions.filter(event_type=EscrowTransaction.EventType.ESCROW_FUNDED).count(), 1)

    @override_settings(PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret', PESAPAL_API_BASE_URL='https://cybqa.pesapal.com/pesapalv3', PESAPAL_IPN_ID='ipn-1')
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_register_ipn_includes_notification_type(self, mock_request):
        mock_request.side_effect = [
            type('Resp', (), {'status_code': 200, 'json': lambda self, d={'token': 'token'}: d, 'raise_for_status': lambda self: None})(),
            type('Resp', (), {'status_code': 200, 'json': lambda self, d={'ipn_id': 'ipn-42'}: d, 'raise_for_status': lambda self: None})(),
        ]

        from payments.gateways.pesapal import PesaPalGateway
        gateway = PesaPalGateway()
        with self.assertLogs('payments.gateways.pesapal', level='INFO') as captured_logs:
            ipn_id = gateway.register_ipn_url('https://example.com/payments/webhooks/pesapal/')

        self.assertEqual(ipn_id, 'ipn-42')
        self.assertEqual(mock_request.call_args_list[1].kwargs['json']['ipn_notification_type'], 'GET')
        self.assertEqual(mock_request.call_args_list[1].kwargs['json']['url'], 'https://example.com/payments/webhooks/pesapal/')
        diagnostic = '\n'.join(captured_logs.output)
        self.assertIn('http_status=200', diagnostic)
        self.assertIn("top_level_fields=['ipn_id']", diagnostic)
        self.assertIn('ipn_id_present=True', diagnostic)
        self.assertNotIn(ipn_id, diagnostic)

    @override_settings(PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret', PESAPAL_API_BASE_URL='https://cybqa.pesapal.com/pesapalv3', PESAPAL_IPN_ID='ipn-1')
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_invalid_failed_and_reversed_statuses_are_rejected(self, mock_request):
        from payments.gateways.pesapal import PesaPalGateway, PaymentGatewayError as PesaPalError

        gateway = PesaPalGateway()
        status_payloads = (
            {'status_code': 0},
            {'status_code': 2},
            {'status_code': 3},
            {'status': 'PENDING'},
        )
        for status_payload in status_payloads:
            token_response = Mock()
            token_response.json.return_value = {'token': 'token'}
            token_response.raise_for_status.return_value = None
            status_response = Mock()
            status_response.json.return_value = status_payload
            status_response.raise_for_status.return_value = None
            mock_request.side_effect = [token_response, status_response]

            with self.subTest(status_payload=status_payload):
                with self.assertRaises(PesaPalError):
                    gateway.verify_transaction('tracking-id')

    @override_settings(PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret', PESAPAL_API_BASE_URL='https://cybqa.pesapal.com/pesapalv3', PESAPAL_IPN_ID='ipn-1')
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_request_mapping_and_status_codes(self, mock_request):
        mock_request.side_effect = [
            type('Resp', (), {'status_code': 200, 'json': lambda self, d={'token': 'token'}: d, 'raise_for_status': lambda self: None})(),
            type('Resp', (), {'status_code': 200, 'json': lambda self, d={
                'status': 'success',
                'redirect_url': 'https://checkout.pesapal.com/redirect',
                'OrderTrackingId': 'tracking-123',
                'OrderMerchantReference': str(self.payment.provider_reference),
            }: d, 'raise_for_status': lambda self: None})(),
        ]

        from payments.gateways.pesapal import PesaPalGateway
        gateway = PesaPalGateway()
        response = gateway.initialize_payment(self.payment, 'https://example.com/callback/')
        self.assertEqual(response['redirect_url'], 'https://checkout.pesapal.com/redirect')
        self.assertEqual(response['OrderMerchantReference'], str(self.payment.provider_reference))
        submit_payload = mock_request.call_args_list[1].kwargs['json']
        self.assertEqual(submit_payload['currency'], 'KES')
        self.assertEqual(submit_payload['country_code'], 'KE')
        self.assertEqual(submit_payload['notification_id'], 'ipn-1')
        self.assertTrue({'id', 'amount', 'description', 'callback_url', 'billing_address'}.issubset(submit_payload))

        mock_request.side_effect = [
            type('Resp', (), {'status_code': 200, 'json': lambda self, d={'token': 'token'}: d, 'raise_for_status': lambda self: None})(),
            type('Resp', (), {'status_code': 200, 'json': lambda self, d={'status_code': 1, 'merchant_reference': str(self.payment.provider_reference), 'amount': '250.00', 'currency': 'KES', 'OrderTrackingId': 'tracking-123'}: d, 'raise_for_status': lambda self: None})(),
        ]
        verified = gateway.verify_transaction('tracking-123')
        self.assertEqual(verified['status'], 'completed')

    @override_settings(PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret', PESAPAL_API_BASE_URL='https://cybqa.pesapal.com/pesapalv3', PESAPAL_IPN_ID='ipn-1')
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_success_alias_is_not_accepted_as_completed(self, mock_request):
        from payments.gateways.pesapal import PesaPalGateway, PaymentGatewayError as PesaPalError

        token_response = Mock()
        token_response.json.return_value = {'token': 'token'}
        token_response.raise_for_status.return_value = None
        status_response = Mock()
        status_response.json.return_value = {'status': 'success'}
        status_response.raise_for_status.return_value = None
        mock_request.side_effect = [token_response, status_response]

        with self.assertRaises(PesaPalError):
            PesaPalGateway().verify_transaction('tracking-id')


class PayoutProtectionTests(TestCase):
    def setUp(self):
        self.buyer = User.objects.create_user(username='buyer2', password='password')
        self.seller = User.objects.create_user(username='seller2', password='password')
        shop = Shop.objects.create(seller=self.seller, shop_name='Second Shop')
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Saw', price=Decimal('120.00'))
        self.order = Order.objects.create(
            buyer=self.buyer,
            seller=self.seller,
            advert=advert,
            amount=Decimal('120.00'),
        )
        self.payment = Payment.objects.create(user=self.buyer, order=self.order, amount=Decimal('120.00'), currency='KES', gateway=Payment.PAYMENT_GATEWAY_PESAPAL)

    @patch('payments.services.get_gateway')
    def test_release_requires_request_and_payout_failure_keeps_escrow_unreleased(self, mock_get_gateway):
        mock_get_gateway.return_value.verify_transaction.return_value = {
            'status': 'completed',
            'merchant_reference': str(self.payment.provider_reference),
            'amount': '120.00',
            'currency': 'KES',
            'OrderTrackingId': 'track-xyz',
        }
        mark_payment_verified(self.payment, mock_get_gateway.return_value.verify_transaction.return_value)
        escrow = Escrow.objects.get(order=self.order)
        escrow.status = Escrow.Status.FUNDED
        escrow.seller_fulfilled_at = timezone.now()
        escrow.save(update_fields=['status', 'seller_fulfilled_at'])

        request_escrow_release = __import__('escrow.services', fromlist=['request_escrow_release']).request_escrow_release
        escrow = request_escrow_release(escrow.pk, self.buyer)
        payout = Mock()
        payout.release.side_effect = RuntimeError('sandbox payout unavailable')

        from escrow.services import release_escrow, PayoutError
        with self.assertRaises(PayoutError):
            release_escrow(escrow.pk, payout)

        escrow.refresh_from_db()
        self.assertEqual(escrow.status, Escrow.Status.RELEASE_REQUESTED)
        self.assertIsNone(escrow.released_at)

    @patch('payments.services.get_gateway')
    def test_no_automatic_release_after_payment_verification(self, mock_get_gateway):
        mock_get_gateway.return_value.verify_transaction.return_value = {
            'status': 'completed',
            'merchant_reference': str(self.payment.provider_reference),
            'amount': '120.00',
            'currency': 'KES',
            'OrderTrackingId': 'track-abc',
        }
        mark_payment_verified(self.payment, mock_get_gateway.return_value.verify_transaction.return_value)
        escrow = Escrow.objects.get(order=self.order)
        self.assertEqual(escrow.status, Escrow.Status.FUNDED)
        self.assertIsNone(escrow.released_at)
