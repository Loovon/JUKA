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

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_resp(json_data, status_code=200):
    """Build a minimal mock that looks like a requests.Response."""
    r = Mock()
    r.status_code = status_code
    r.json.return_value = json_data
    r.raise_for_status.return_value = None
    return r


_TOKEN_RESP = _mock_resp({'token': 'tok'})


# ---------------------------------------------------------------------------
# PaymentVerificationTests
# ---------------------------------------------------------------------------

class PaymentVerificationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.buyer  = User.objects.create_user(username='buyer',  password='password')
        self.seller = User.objects.create_user(username='seller', password='password')
        shop   = Shop.objects.create(seller=self.seller, shop_name='Seller Shop')
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Drill', price=Decimal('250.00'))
        self.order = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert,
            amount=Decimal('250.00'), buyer_notes='Please deliver soon.',
        )
        self.payment = Payment.objects.create(
            user=self.buyer, order=self.order,
            amount=Decimal('250.00'), currency='KES',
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

    # ── Verification / escrow ────────────────────────────────────────────────

    @patch('payments.services.get_gateway')
    def test_successful_verification_funds_escrow_once(self, mock_gw):
        mock_gw.return_value.verify_transaction.return_value = self.verified_payload()
        payment = mark_payment_verified(self.payment, self.verified_payload())
        escrow  = Escrow.objects.get(order=self.order)
        self.order.refresh_from_db()

        self.assertEqual(payment.status, Payment.STATUS_VERIFIED)
        self.assertEqual(self.order.status, 'accepted')
        self.assertEqual(escrow.amount,   Decimal('250.00'))
        self.assertEqual(escrow.currency, 'KES')
        self.assertEqual(escrow.status,   Escrow.Status.FUNDED)
        self.assertEqual(PaymentEvent.objects.filter(payment=self.payment).count(), 1)

        # Second call is idempotent — no second escrow created
        mark_payment_verified(self.payment, self.verified_payload())
        self.assertEqual(Escrow.objects.filter(order=self.order).count(), 1)

    @patch('payments.services.get_gateway')
    def test_failed_and_invalid_verification_do_not_fund_escrow(self, mock_gw):
        for bad_payload in [
            self.verified_payload(status='failed'),
            self.verified_payload(status='reversed'),
            self.verified_payload(merchant_reference='wrong-ref'),
        ]:
            with self.subTest(payload=bad_payload):
                with self.assertRaises(PaymentVerificationError):
                    mark_payment_verified(self.payment, bad_payload)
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
    def test_repeated_pesapal_callbacks_verify_and_fund_only_once(self, mock_gw):
        mock_gw.return_value.verify_transaction.return_value = self.verified_payload()
        url  = reverse('pesapal_callback')
        data = {
            'OrderTrackingId':       'tracking-123',
            'OrderMerchantReference': str(self.payment.provider_reference),
        }
        r1 = Client().get(url, data)
        r2 = Client().get(url, data)

        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(mock_gw.return_value.verify_transaction.call_count, 2)
        mock_gw.return_value.verify_transaction.assert_called_with('tracking-123')
        self.assertEqual(
            PaymentEvent.objects.filter(payment=self.payment, event_type='payment_verified').count(), 1
        )
        escrow = Escrow.objects.get(order=self.order)
        self.assertEqual(escrow.status, Escrow.Status.FUNDED)
        self.assertIsNone(escrow.released_at)
        self.assertEqual(
            escrow.transactions.filter(event_type=EscrowTransaction.EventType.ESCROW_FUNDED).count(), 1
        )

    # ── IPN registration ─────────────────────────────────────────────────────

    @override_settings(
        PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret',
        PESAPAL_API_BASE_URL='https://cybqa.pesapal.com/pesapalv3', PESAPAL_IPN_ID='ipn-1',
    )
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_register_ipn_includes_notification_type(self, mock_req):
        mock_req.side_effect = [
            _mock_resp({'token': 'token'}),
            _mock_resp({'ipn_id': 'ipn-42'}),
        ]
        from payments.gateways.pesapal import PesaPalGateway
        gw = PesaPalGateway()
        with self.assertLogs('payments.gateways.pesapal', level='INFO') as logs:
            ipn_id = gw.register_ipn_url('https://example.com/payments/webhooks/pesapal/')

        self.assertEqual(ipn_id, 'ipn-42')
        call_json = mock_req.call_args_list[1].kwargs['json']
        self.assertEqual(call_json['ipn_notification_type'], 'GET')
        self.assertEqual(call_json['url'], 'https://example.com/payments/webhooks/pesapal/')
        log_text = '\n'.join(logs.output)
        self.assertIn('http_status=200',           log_text)
        self.assertIn("top_level_fields=['ipn_id']", log_text)
        self.assertIn('ipn_id_present=True',        log_text)
        self.assertNotIn(ipn_id,                    log_text)

    # ── verify_transaction status codes ──────────────────────────────────────

    @override_settings(
        PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret',
        PESAPAL_API_BASE_URL='https://cybqa.pesapal.com/pesapalv3', PESAPAL_IPN_ID='ipn-1',
    )
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_invalid_failed_and_reversed_statuses_are_rejected(self, mock_req):
        from payments.gateways.pesapal import PesaPalGateway, PaymentGatewayError as GWError
        gw = PesaPalGateway()
        for bad in ({'status_code': 0}, {'status_code': 2}, {'status_code': 3}, {'status': 'PENDING'}):
            mock_req.side_effect = [_mock_resp({'token': 'token'}), _mock_resp(bad)]
            with self.subTest(payload=bad):
                with self.assertRaises(GWError):
                    gw.verify_transaction('tracking-id')

    @override_settings(
        PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret',
        PESAPAL_API_BASE_URL='https://cybqa.pesapal.com/pesapalv3', PESAPAL_IPN_ID='ipn-1',
    )
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_success_alias_is_not_accepted_as_completed(self, mock_req):
        from payments.gateways.pesapal import PesaPalGateway, PaymentGatewayError as GWError
        mock_req.side_effect = [_mock_resp({'token': 'token'}), _mock_resp({'status': 'success'})]
        with self.assertRaises(GWError):
            PesaPalGateway().verify_transaction('tracking-id')

    # ── initialize_payment: legacy "success" status ───────────────────────────

    @override_settings(
        PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret',
        PESAPAL_API_BASE_URL='https://cybqa.pesapal.com/pesapalv3', PESAPAL_IPN_ID='ipn-1',
    )
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_request_mapping_and_status_codes(self, mock_req):
        from payments.gateways.pesapal import PesaPalGateway
        gw = PesaPalGateway()

        # initialize_payment with "status":"success"
        mock_req.side_effect = [
            _mock_resp({'token': 'token'}),
            _mock_resp({
                'status': 'success',
                'redirect_url': 'https://checkout.pesapal.com/redirect',
                'OrderTrackingId': 'tracking-123',
                'OrderMerchantReference': str(self.payment.provider_reference),
            }),
        ]
        response = gw.initialize_payment(self.payment, 'https://example.com/callback/')
        self.assertEqual(response['redirect_url'], 'https://checkout.pesapal.com/redirect')
        self.assertEqual(response['OrderMerchantReference'], str(self.payment.provider_reference))
        submit = mock_req.call_args_list[1].kwargs['json']
        self.assertEqual(submit['currency'],        'KES')
        self.assertEqual(submit['country_code'],    'KE')
        self.assertEqual(submit['notification_id'], 'ipn-1')
        self.assertTrue({'id', 'amount', 'description', 'callback_url', 'billing_address'}.issubset(submit))

        # verify_transaction with status_code=1 (completed)
        mock_req.side_effect = [
            _mock_resp({'token': 'token'}),
            _mock_resp({
                'status_code': 1,
                'merchant_reference': str(self.payment.provider_reference),
                'amount': '250.00', 'currency': 'KES',
                'OrderTrackingId': 'tracking-123',
            }),
        ]
        verified = gw.verify_transaction('tracking-123')
        self.assertEqual(verified['status'], 'completed')

    # ── Regression: production PesaPal returns "status":"200" ────────────────

    @override_settings(
        PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret',
        PESAPAL_API_BASE_URL='https://pay.pesapal.com/v3', PESAPAL_IPN_ID='ipn-1',
    )
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_status_200_string_is_accepted(self, mock_req):
        """
        Production PesaPal SubmitOrderRequest returns {"status":"200","error":null,
        "redirect_url":"https://..."}.  The gateway must accept this and return
        the checkout URL — not raise PaymentGatewayError.
        Bug: the previous check only accepted None/'success'/'SUCCESS'/'OK'.
        """
        from payments.gateways.pesapal import PesaPalGateway, PaymentGatewayError as GWError
        gw = PesaPalGateway()

        checkout_url = 'https://pay.pesapal.com/iframe/PesapalIframe3/Index?OrderTrackingId=abc'
        mock_req.side_effect = [
            _mock_resp({'token': 'token'}),
            _mock_resp({
                'status': '200',
                'error': None,
                'redirect_url': checkout_url,
                'order_tracking_id': 'abc',
                'merchant_reference': str(self.payment.provider_reference),
            }),
        ]
        response = gw.initialize_payment(self.payment, 'https://juka.co.ke/payments/webhooks/pesapal/')

        # Must succeed and surface the checkout URL
        self.assertEqual(response['redirect_url'], checkout_url)

    @override_settings(
        PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret',
        PESAPAL_API_BASE_URL='https://pay.pesapal.com/v3', PESAPAL_IPN_ID='ipn-1',
    )
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_error_status_is_still_rejected(self, mock_req):
        """
        A response with status='error' and no redirect_url must still raise.
        """
        from payments.gateways.pesapal import PesaPalGateway, PaymentGatewayError as GWError
        gw = PesaPalGateway()

        mock_req.side_effect = [
            _mock_resp({'token': 'token'}),
            _mock_resp({
                'status': 'error',
                'message': 'Invalid IPN notification ID.',
                'error': {'code': 'invalid_request'},
                'redirect_url': '',
            }),
        ]
        with self.assertRaises(GWError):
            gw.initialize_payment(self.payment, 'https://juka.co.ke/payments/webhooks/pesapal/')

    @override_settings(
        PESAPAL_CONSUMER_KEY='key', PESAPAL_CONSUMER_SECRET='secret',
        PESAPAL_API_BASE_URL='https://pay.pesapal.com/v3', PESAPAL_IPN_ID='ipn-1',
    )
    @patch('payments.gateways.pesapal.requests.request')
    def test_pesapal_missing_redirect_url_is_rejected(self, mock_req):
        """
        A response with a successful status but no redirect_url must raise.
        """
        from payments.gateways.pesapal import PesaPalGateway, PaymentGatewayError as GWError
        gw = PesaPalGateway()

        mock_req.side_effect = [
            _mock_resp({'token': 'token'}),
            _mock_resp({
                'status': '200',
                'error': None,
                'redirect_url': '',          # empty — should be rejected
                'order_tracking_id': 'xyz',
            }),
        ]
        with self.assertRaises(GWError) as ctx:
            gw.initialize_payment(self.payment, 'https://juka.co.ke/payments/webhooks/pesapal/')
        self.assertIn('HTTPS', str(ctx.exception))


# ---------------------------------------------------------------------------
# PayoutProtectionTests
# ---------------------------------------------------------------------------

class PayoutProtectionTests(TestCase):
    def setUp(self):
        self.buyer  = User.objects.create_user(username='buyer2',  password='password')
        self.seller = User.objects.create_user(username='seller2', password='password')
        shop   = Shop.objects.create(seller=self.seller, shop_name='Second Shop')
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Saw', price=Decimal('120.00'))
        self.order = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert, amount=Decimal('120.00'),
        )
        self.payment = Payment.objects.create(
            user=self.buyer, order=self.order,
            amount=Decimal('120.00'), currency='KES',
            gateway=Payment.PAYMENT_GATEWAY_PESAPAL,
        )

    def _verified_payload(self):
        return {
            'status': 'completed',
            'merchant_reference': str(self.payment.provider_reference),
            'amount': '120.00', 'currency': 'KES',
            'OrderTrackingId': 'track-xyz',
        }

    @patch('payments.services.get_gateway')
    def test_release_requires_request_and_payout_failure_keeps_escrow_unreleased(self, mock_gw):
        mock_gw.return_value.verify_transaction.return_value = self._verified_payload()
        mark_payment_verified(self.payment, self._verified_payload())
        escrow = Escrow.objects.get(order=self.order)
        escrow.status = Escrow.Status.FUNDED
        escrow.seller_fulfilled_at = timezone.now()
        escrow.save(update_fields=['status', 'seller_fulfilled_at'])

        from escrow.services import request_escrow_release, release_escrow, PayoutError
        escrow = request_escrow_release(escrow.pk, self.buyer)
        payout = Mock()
        payout.release.side_effect = RuntimeError('sandbox payout unavailable')

        with self.assertRaises(PayoutError):
            release_escrow(escrow.pk, payout)

        escrow.refresh_from_db()
        self.assertEqual(escrow.status,  Escrow.Status.RELEASE_REQUESTED)
        self.assertIsNone(escrow.released_at)

    @patch('payments.services.get_gateway')
    def test_no_automatic_release_after_payment_verification(self, mock_gw):
        payload = {
            'status': 'completed',
            'merchant_reference': str(self.payment.provider_reference),
            'amount': '120.00', 'currency': 'KES',
            'OrderTrackingId': 'track-abc',
        }
        mock_gw.return_value.verify_transaction.return_value = payload
        mark_payment_verified(self.payment, payload)
        escrow = Escrow.objects.get(order=self.order)
        self.assertEqual(escrow.status, Escrow.Status.FUNDED)
        self.assertIsNone(escrow.released_at)


# ---------------------------------------------------------------------------
# IpnHardeningTests — Phase 2
# ---------------------------------------------------------------------------

class IpnHardeningTests(TestCase):
    """
    Tests for the hardened pesapal_callback view (Phase 2).
    All gateway calls are mocked — no real network requests.
    """

    def setUp(self):
        self.buyer  = User.objects.create_user(username='ipn_buyer',  password='password')
        self.seller = User.objects.create_user(username='ipn_seller', password='password')
        shop   = Shop.objects.create(seller=self.seller, shop_name='IPN Shop')
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Widget', price=Decimal('500.00'))
        self.order = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert,
            amount=Decimal('500.00'),
        )
        self.payment = Payment.objects.create(
            user=self.buyer, order=self.order,
            amount=Decimal('500.00'), currency='KES',
            gateway=Payment.PAYMENT_GATEWAY_PESAPAL,
        )
        self.url = reverse('pesapal_callback')

    def _verified_payload(self):
        return {
            'status': 'completed',
            'merchant_reference': str(self.payment.provider_reference),
            'amount': '500.00',
            'currency': 'KES',
            'OrderTrackingId': 'abc12345-1234-1234-1234-abcdef123456',
        }

    # ── Tracking-id hygiene ───────────────────────────────────────────────

    def test_invalid_tracking_id_returns_400_and_no_gateway_call(self):
        """Non-[A-Za-z0-9-] characters must return 400 without calling the gateway."""
        with patch('payments.views.get_gateway') as mock_gw:
            resp = Client().get(self.url, {
                'OrderTrackingId': '<script>alert(1)</script>',
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        self.assertEqual(resp.status_code, 400)
        mock_gw.assert_not_called()

    def test_tracking_id_over_64_chars_returns_400(self):
        """A tracking id longer than 64 characters is rejected with 400."""
        long_id = 'a' * 65
        with patch('payments.views.get_gateway') as mock_gw:
            resp = Client().get(self.url, {
                'OrderTrackingId': long_id,
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        self.assertEqual(resp.status_code, 400)
        mock_gw.assert_not_called()

    def test_valid_tracking_id_proceeds_to_verification(self):
        """A valid tracking id (letters, digits, hyphens, ≤64) passes the gate."""
        with patch('payments.views.get_gateway') as mock_gw:
            mock_gw.return_value.verify_transaction.return_value = self._verified_payload()
            resp = Client().get(self.url, {
                'OrderTrackingId': 'abc-123-DEF',
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        # verify_transaction should have been called (gate passed)
        mock_gw.return_value.verify_transaction.assert_called_once()

    def test_merchant_ref_only_does_not_trigger_tracking_id_gate(self):
        """When no tracking id is provided, the UUID gate must not block the request."""
        with patch('payments.views.get_gateway') as mock_gw:
            mock_gw.return_value.verify_transaction.return_value = self._verified_payload()
            resp = Client().get(self.url, {
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        # Gate must not have returned 400
        self.assertNotEqual(resp.status_code, 400)

    # ── IPN logging ───────────────────────────────────────────────────────

    def test_ipn_logs_ip_and_masked_tracking_id(self):
        """Every IPN call must emit an INFO log with ip= and tracking_id= (masked)."""
        with self.assertLogs('payments.views', level='INFO') as cm:
            with patch('payments.views.get_gateway') as mock_gw:
                mock_gw.return_value.verify_transaction.return_value = self._verified_payload()
                Client().get(self.url, {
                    'OrderTrackingId': 'abc12345-1234-1234-1234-abcdef123456',
                    'OrderMerchantReference': str(self.payment.provider_reference),
                })
        log_text = '\n'.join(cm.output)
        self.assertIn('ip=', log_text)
        self.assertIn('tracking_id=', log_text)
        # Full tracking id must NOT appear in logs (masking)
        self.assertNotIn('abc12345-1234-1234-1234-abcdef123456', log_text)

    def test_malformed_tracking_id_logged_at_warning(self):
        """A malformed tracking id must be logged at WARNING before the 400."""
        with self.assertLogs('payments.views', level='WARNING') as cm:
            Client().get(self.url, {
                'OrderTrackingId': '../../etc/passwd',
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        log_text = '\n'.join(cm.output)
        self.assertIn('WARNING', log_text)
        self.assertIn('malformed', log_text.lower())

    # ── No payment state in error responses ──────────────────────────────

    def test_error_response_contains_no_payment_state(self):
        """Error bodies must not expose amount, order id, or escrow status."""
        with patch('payments.views.get_gateway') as mock_gw:
            mock_gw.return_value.verify_transaction.side_effect = Exception('boom')
            resp = Client().get(self.url, {
                'OrderTrackingId': 'abc-123',
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        self.assertEqual(resp.status_code, 400)
        body = resp.content.decode()
        self.assertNotIn('500', body)
        self.assertNotIn(str(self.order.id), body)
        self.assertNotIn(str(self.payment.amount), body)

    # ── GET and POST both accepted ────────────────────────────────────────

    def test_get_method_accepted(self):
        """PesaPal v3 delivers IPNs as GET; the endpoint must accept GET."""
        with patch('payments.views.get_gateway') as mock_gw:
            mock_gw.return_value.verify_transaction.return_value = self._verified_payload()
            resp = Client().get(self.url, {
                'OrderTrackingId': 'abc-123',
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        self.assertNotEqual(resp.status_code, 405)

    def test_post_method_accepted(self):
        """Endpoint must also accept POST (some proxy/webhook setups use POST)."""
        with patch('payments.views.get_gateway') as mock_gw:
            mock_gw.return_value.verify_transaction.return_value = self._verified_payload()
            resp = Client().post(self.url, {
                'OrderTrackingId': 'abc-123',
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        self.assertNotEqual(resp.status_code, 405)

    # ── Acknowledgement format ────────────────────────────────────────────

    def test_successful_ipn_returns_json_acknowledgement(self):
        """A successfully processed IPN returns the PesaPal v3 JSON acknowledgement."""
        with patch('payments.views.get_gateway') as mock_gw:
            mock_gw.return_value.verify_transaction.return_value = self._verified_payload()
            resp = Client().get(self.url, {
                'OrderTrackingId': 'abc-12345',
                'OrderMerchantReference': str(self.payment.provider_reference),
                'OrderNotificationType': 'IPNCHANGE',
            })
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn('orderNotificationType', data)
        self.assertIn('orderTrackingId', data)
        self.assertIn('orderMerchantReference', data)
        self.assertEqual(data['status'], 200)

    # ── Terms §4 escrow limits ────────────────────────────────────────────

    def test_order_below_minimum_is_rejected_at_initiation(self):
        """Orders below KSh 100 must be rejected at payment initiation."""
        shop, _ = Shop.objects.get_or_create(seller=self.seller, defaults={'shop_name': 'IPN Shop'})
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Cheap', price=Decimal('50.00'))
        order  = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert, amount=Decimal('50.00'),
        )
        c = Client()
        c.login(username='ipn_buyer', password='password')
        resp = c.post(reverse('initiate_payment', kwargs={'order_id': order.id}), {'gateway': 'pesapal'})
        self.assertEqual(resp.status_code, 400)
        self.assertIn('100', resp.json()['message'])

    def test_order_above_maximum_is_rejected_at_initiation(self):
        """Orders above KSh 500,000 must be rejected at payment initiation."""
        shop, _ = Shop.objects.get_or_create(seller=self.seller, defaults={'shop_name': 'IPN Shop'})
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Expensive', price=Decimal('600000.00'))
        order  = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert, amount=Decimal('600000.00'),
        )
        c = Client()
        c.login(username='ipn_buyer', password='password')
        resp = c.post(reverse('initiate_payment', kwargs={'order_id': order.id}), {'gateway': 'pesapal'})
        self.assertEqual(resp.status_code, 400)
        self.assertIn('500,000', resp.json()['message'])

    def test_tracking_id_exactly_8_chars_is_accepted(self):
        # Minimum valid tracking id is 8 characters.
        with patch('payments.views.get_gateway') as mock_gw:
            mock_gw.return_value.verify_transaction.return_value = self._verified_payload()
            resp = Client().get(self.url, {
                'OrderTrackingId': 'abc-1234',
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        self.assertNotEqual(resp.status_code, 400)

    def test_tracking_id_7_chars_is_rejected(self):
        # A tracking id shorter than 8 characters must be rejected.
        with patch('payments.views.get_gateway') as mock_gw:
            resp = Client().get(self.url, {
                'OrderTrackingId': 'abc-123',
                'OrderMerchantReference': str(self.payment.provider_reference),
            })
        self.assertEqual(resp.status_code, 400)
        mock_gw.assert_not_called()

    @override_settings(PESAPAL_CALLBACK_URL='https://example.com/cb/')
    def test_order_exactly_minimum_is_accepted(self):
        # An order of exactly KSh 100 must pass the escrow limit check.
        from decimal import Decimal as D
        from django.core.exceptions import ImproperlyConfigured
        shop, _ = Shop.objects.get_or_create(seller=self.seller, defaults={'shop_name': 'IPN Shop'})
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Min', price=D('100.00'))
        order = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert, amount=D('100.00'),
        )
        c = Client()
        c.login(username='ipn_buyer', password='password')
        # Will fail at gateway level (no real PesaPal) but must NOT return 400 from the limits check
        with patch('orders.views.start_payment', side_effect=ImproperlyConfigured('gateway')):
            resp = c.post(reverse('initiate_payment', kwargs={'order_id': order.id}), {'gateway': 'pesapal'})
        self.assertNotEqual(resp.status_code, 400)

    @override_settings(PESAPAL_CALLBACK_URL='https://example.com/cb/')
    def test_order_exactly_maximum_is_accepted(self):
        # An order of exactly KSh 500,000 must pass the escrow limit check.
        from decimal import Decimal as D
        from django.core.exceptions import ImproperlyConfigured
        shop, _ = Shop.objects.get_or_create(seller=self.seller, defaults={'shop_name': 'IPN Shop'})
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Max', price=D('500000.00'))
        order = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert, amount=D('500000.00'),
        )
        c = Client()
        c.login(username='ipn_buyer', password='password')
        with patch('orders.views.start_payment', side_effect=ImproperlyConfigured('gateway')):
            resp = c.post(reverse('initiate_payment', kwargs={'order_id': order.id}), {'gateway': 'pesapal'})
        self.assertNotEqual(resp.status_code, 400)
