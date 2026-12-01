from decimal import Decimal
from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from orders.models import Order
from payments.models import Payment
from sellers.models import Advert, Shop
from .models import Escrow, EscrowTransaction
from .services import EscrowTransitionError, PayoutError, mark_escrow_refunded, mark_seller_fulfilled, open_escrow_dispute, release_escrow, request_escrow_release

User = get_user_model()


class EscrowBehaviorTests(TestCase):
    def setUp(self):
        self.buyer = User.objects.create_user(username='buyer-escrow', password='password')
        self.seller = User.objects.create_user(username='seller-escrow', password='password')
        shop = Shop.objects.create(seller=self.seller, shop_name='Escrow Shop')
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Bench', price=Decimal('300.00'))
        self.order = Order.objects.create(
            buyer=self.buyer,
            seller=self.seller,
            advert=advert,
            amount=Decimal('300.00'),
            status='accepted',
            funds_held=True,
        )
        self.payment = Payment.objects.create(
            user=self.buyer,
            order=self.order,
            amount=Decimal('300.00'),
            currency='KES',
            status=Payment.STATUS_VERIFIED,
        )

    def test_funding_and_duplicate_requests_are_idempotent(self):
        escrow, created = Escrow.objects.get_or_create(
            order=self.order,
            defaults={'amount': self.order.amount, 'currency': 'KES', 'status': Escrow.Status.FUNDED, 'funded_at': timezone.now()},
        )
        self.assertTrue(created)
        self.assertEqual(escrow.amount, Decimal('300.00'))
        self.assertEqual(escrow.currency, 'KES')

        duplicate, created_again = Escrow.objects.get_or_create(order=self.order, defaults={'amount': self.order.amount, 'currency': 'KES', 'status': Escrow.Status.FUNDED})
        self.assertFalse(created_again)
        self.assertEqual(duplicate.pk, escrow.pk)

    def test_release_requires_buyer_request_and_payout_reference(self):
        self.order.status = 'accepted'
        self.order.save(update_fields=['status'])
        escrow = Escrow.objects.create(order=self.order, amount=self.order.amount, currency='KES', status=Escrow.Status.FUNDED, funded_at=timezone.now(), seller_fulfilled_at=timezone.now())
        with self.assertRaises(EscrowTransitionError):
            request_escrow_release(escrow.pk, self.seller)

        requested = request_escrow_release(escrow.pk, self.buyer)
        self.assertEqual(requested.status, Escrow.Status.RELEASE_REQUESTED)
        requested_at = requested.release_requested_at
        requested_again = request_escrow_release(escrow.pk, self.buyer)
        self.assertEqual(requested_again.status, Escrow.Status.RELEASE_REQUESTED)
        self.assertEqual(requested_again.release_requested_at, requested_at)

        payout = Mock()
        payout.release.return_value = {'reference': 'sandbox-123', 'status': 'accepted'}
        released = release_escrow(escrow.pk, payout)
        self.assertEqual(released.status, Escrow.Status.RELEASED)
        self.assertEqual(released.payout_reference, 'sandbox-123')

    def test_refund_and_dispute_block_release(self):
        self.order.status = 'accepted'
        self.order.save(update_fields=['status'])
        escrow = Escrow.objects.create(order=self.order, amount=self.order.amount, currency='KES', status=Escrow.Status.FUNDED, funded_at=timezone.now(), seller_fulfilled_at=timezone.now())
        request_escrow_release(escrow.pk, self.buyer)
        self.assertEqual(escrow.status, Escrow.Status.FUNDED)

        mark_escrow_refunded(escrow.pk)
        with self.assertRaises(EscrowTransitionError):
            release_escrow(escrow.pk, Mock())

        other_advert = Advert.objects.create(shop=self.order.advert.shop, seller=self.seller, title='Other bench', price=Decimal('100.00'))
        other_order = Order.objects.create(buyer=self.buyer, seller=self.seller, advert=other_advert, amount=Decimal('100.00'), status='accepted')
        escrow = Escrow.objects.create(order=other_order, amount=other_order.amount, currency='KES', status=Escrow.Status.FUNDED, funded_at=timezone.now(), seller_fulfilled_at=timezone.now())
        open_escrow_dispute(escrow.pk, reason='damaged item')
        with self.assertRaises(EscrowTransitionError):
            release_escrow(escrow.pk, Mock())

    def test_payout_failure_keeps_escrow_unreleased(self):
        self.order.status = 'accepted'
        self.order.save(update_fields=['status'])
        escrow = Escrow.objects.create(order=self.order, amount=self.order.amount, currency='KES', status=Escrow.Status.FUNDED, funded_at=timezone.now(), seller_fulfilled_at=timezone.now())
        request_escrow_release(escrow.pk, self.buyer)

        payout = Mock()
        payout.release.side_effect = RuntimeError('gateway error')
        with self.assertRaises(PayoutError):
            release_escrow(escrow.pk, payout)

        escrow.refresh_from_db()
        self.assertEqual(escrow.status, Escrow.Status.RELEASE_REQUESTED)
        self.assertIsNone(escrow.released_at)
        self.assertTrue(escrow.transactions.filter(event_type=EscrowTransaction.EventType.PAYOUT_FAILED).exists())

    def test_seller_fulfillment_is_required_before_buyer_release(self):
        self.order.status = 'accepted'
        self.order.save(update_fields=['status'])
        escrow = Escrow.objects.create(order=self.order, amount=self.order.amount, currency='KES', status=Escrow.Status.FUNDED, funded_at=timezone.now())
        with self.assertRaises(EscrowTransitionError):
            request_escrow_release(escrow.pk, self.buyer)

        completed = mark_seller_fulfilled(escrow.pk, self.seller)
        self.assertIsNotNone(completed.seller_fulfilled_at)


# ---------------------------------------------------------------------------
# DisputeResolutionTests
# ---------------------------------------------------------------------------

class DisputeResolutionTests(TestCase):
    def setUp(self):
        from django.urls import reverse
        from orders.models import Dispute

        self.staff   = User.objects.create_user(username='staff_user',  password='password', is_staff=True)
        self.buyer   = User.objects.create_user(username='disp_buyer',  password='password')
        self.seller  = User.objects.create_user(username='disp_seller', password='password')
        shop         = Shop.objects.create(seller=self.seller, shop_name='Disp Shop')
        advert       = Advert.objects.create(shop=shop, seller=self.seller, title='Item', price=Decimal('200.00'))
        self.order   = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert,
            amount=Decimal('200.00'), status='disputed', funds_held=True,
        )
        self.payment = Payment.objects.create(
            user=self.buyer, order=self.order,
            amount=Decimal('200.00'), currency='KES',
            status=Payment.STATUS_VERIFIED,
        )
        self.escrow  = Escrow.objects.create(
            order=self.order, amount=Decimal('200.00'), currency='KES',
            status=Escrow.Status.DISPUTED,
        )
        self.dispute = Dispute.objects.create(
            order=self.order, initiated_by=self.buyer,
            reason='damaged', description='Item arrived broken.',
        )
        self.url = reverse('resolve_dispute', kwargs={'dispute_id': self.dispute.pk})

    def test_invalid_decision_returns_400(self):
        # A decision value other than refund_buyer/favor_seller must return 400.
        from django.test import Client
        c = Client()
        c.login(username='staff_user', password='password')
        resp = c.post(self.url, {'decision': 'dismiss', 'resolution': 'test'})
        self.assertEqual(resp.status_code, 400)

    def test_already_resolved_dispute_returns_409(self):
        # Resolving an already-resolved dispute must return 409.
        from orders.models import Dispute as D
        D.objects.filter(pk=self.dispute.pk).update(status='resolved')
        from django.test import Client
        c = Client()
        c.login(username='staff_user', password='password')
        resp = c.post(self.url, {'decision': 'favor_seller', 'resolution': 'test'})
        self.assertEqual(resp.status_code, 409)

    def test_transaction_rollback_on_escrow_error(self):
        # If resolve_escrow_dispute raises EscrowTransitionError, the dispute
        # and order must remain unchanged (atomic rollback).
        from unittest.mock import patch
        from django.test import Client
        c = Client()
        c.login(username='staff_user', password='password')
        with patch('orders.views.resolve_escrow_dispute',
                   side_effect=EscrowTransitionError('forced error')):
            resp = c.post(self.url, {'decision': 'refund_buyer', 'resolution': 'test'})
        self.assertEqual(resp.status_code, 409)
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.status, 'open')  # unchanged
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'disputed')  # unchanged

    def test_favor_seller_records_dispute_resolved_event(self):
        # favor_seller must record a DISPUTE_RESOLVED EscrowTransaction.
        from django.test import Client
        c = Client()
        c.login(username='staff_user', password='password')
        c.post(self.url, {'decision': 'favor_seller', 'resolution': 'Seller wins.'})
        self.assertTrue(
            EscrowTransaction.objects.filter(
                escrow=self.escrow,
                event_type='dispute_resolved',
            ).exists()
        )

    def test_favor_seller_message_does_not_say_paid(self):
        # The favor_seller response message must match the required wording.
        from django.test import Client
        c = Client()
        c.login(username='staff_user', password='password')
        resp = c.post(self.url, {'decision': 'favor_seller', 'resolution': 'Seller wins.'})
        msg = resp.json().get('message', '')
        self.assertIn('seller is not paid until release is completed', msg)


# ---------------------------------------------------------------------------
# CompleteOrderGateTests
# ---------------------------------------------------------------------------

class CompleteOrderGateTests(TestCase):
    def setUp(self):
        from django.urls import reverse

        self.buyer  = User.objects.create_user(username='gate_buyer',  password='password')
        self.seller = User.objects.create_user(username='gate_seller', password='password')
        shop        = Shop.objects.create(seller=self.seller, shop_name='Gate Shop')
        advert      = Advert.objects.create(shop=shop, seller=self.seller, title='Widget', price=Decimal('150.00'))
        self.order  = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert,
            amount=Decimal('150.00'), status='accepted', funds_held=True,
        )
        self.url = reverse('complete_order', kwargs={'order_id': self.order.pk})

    def test_seller_cannot_call_complete_order(self):
        # complete_order is buyer-only; the seller must get a 404 (order lookup filters by buyer).
        from django.test import Client
        self.order.status = 'in_progress'
        self.order.save(update_fields=['status'])
        c = Client()
        c.login(username='gate_seller', password='password')
        resp = c.post(self.url)
        self.assertEqual(resp.status_code, 404)


# ---------------------------------------------------------------------------
# CommissionEngineTests -- Phase 4B
# ---------------------------------------------------------------------------

class CommissionEngineTests(TestCase):
    def test_typical_hustler_rate(self):
        from escrow.commission import calculate_commission, calculate_seller_net
        commission = calculate_commission(Decimal('1000.00'), Decimal('0.08'))
        self.assertEqual(commission, Decimal('80.00'))
        self.assertEqual(calculate_seller_net(Decimal('1000.00'), Decimal('0.08')), Decimal('920.00'))

    def test_gross_equals_commission_plus_net(self):
        from escrow.commission import calculate_commission, calculate_seller_net
        for amount in [Decimal('100.00'), Decimal('500000.00'), Decimal('333.33'), Decimal('0.00')]:
            with self.subTest(amount=amount):
                c = calculate_commission(amount, Decimal('0.05'))
                n = calculate_seller_net(amount, Decimal('0.05'))
                self.assertEqual(amount, c + n)

    def test_zero_amount_returns_zero(self):
        from escrow.commission import calculate_commission
        self.assertEqual(calculate_commission(Decimal('0'), Decimal('0.08')), Decimal('0.00'))

    def test_zero_rate_returns_zero_commission(self):
        from escrow.commission import calculate_commission, calculate_seller_net
        self.assertEqual(calculate_commission(Decimal('500.00'), Decimal('0')), Decimal('0.00'))
        self.assertEqual(calculate_seller_net(Decimal('500.00'), Decimal('0')), Decimal('500.00'))

    def test_negative_amount_raises(self):
        from escrow.commission import calculate_commission
        with self.assertRaises(ValueError):
            calculate_commission(Decimal('-1.00'), Decimal('0.05'))

    def test_rate_above_one_raises(self):
        from escrow.commission import calculate_commission
        with self.assertRaises(ValueError):
            calculate_commission(Decimal('100.00'), Decimal('1.01'))

    def test_rate_below_zero_raises(self):
        from escrow.commission import calculate_commission
        with self.assertRaises(ValueError):
            calculate_commission(Decimal('100.00'), Decimal('-0.01'))

    def test_rounding_half_up(self):
        from escrow.commission import calculate_commission
        # 66.67 * 0.025 = 1.66675 -- rounds UP to 1.67
        self.assertEqual(calculate_commission(Decimal('66.67'), Decimal('0.025')), Decimal('1.67'))

    def test_plan_based_rate_from_subscription(self):
        from escrow.commission import get_commission_rate
        from sellers.models import SellerSubscription
        seller = User.objects.create_user(username='rate_seller', password='p')
        SellerSubscription.objects.create(seller=seller, plan='pro', is_active=True)
        self.assertEqual(get_commission_rate(seller), Decimal('0.025'))

    def test_no_subscription_uses_hustler_fallback(self):
        from escrow.commission import get_commission_rate
        seller = User.objects.create_user(username='nosub_seller', password='p')
        self.assertEqual(get_commission_rate(seller), Decimal('0.08'))

    def test_inactive_subscription_uses_hustler_fallback(self):
        from escrow.commission import get_commission_rate
        from sellers.models import SellerSubscription
        seller = User.objects.create_user(username='inactive_seller', password='p')
        SellerSubscription.objects.create(seller=seller, plan='pro', is_active=False)
        self.assertEqual(get_commission_rate(seller), Decimal('0.08'))


# ---------------------------------------------------------------------------
# ReleaseWithCommissionTests -- Phase 4B
# ---------------------------------------------------------------------------

class ReleaseWithCommissionTests(TestCase):
    def setUp(self):
        self.buyer  = User.objects.create_user(username='comm_buyer',  password='p')
        self.seller = User.objects.create_user(username='comm_seller', password='p')
        from sellers.models import SellerSubscription
        SellerSubscription.objects.create(seller=self.seller, plan='verified', is_active=True)
        shop   = Shop.objects.create(seller=self.seller, shop_name='Commission Shop')
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Item', price=Decimal('1000.00'))
        self.order = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert,
            amount=Decimal('1000.00'), status='in_progress', funds_held=True,
        )
        Payment.objects.create(
            user=self.buyer, order=self.order,
            amount=Decimal('1000.00'), currency='KES', status=Payment.STATUS_VERIFIED,
        )
        self.escrow = Escrow.objects.create(
            order=self.order, amount=Decimal('1000.00'), currency='KES',
            status=Escrow.Status.FUNDED, funded_at=timezone.now(),
            seller_fulfilled_at=timezone.now(),
        )

    def test_release_records_commission_and_payout_amount(self):
        payout = Mock()
        payout.release.return_value = {'reference': 'ref-1', 'status': 'accepted'}
        request_escrow_release(self.escrow.pk, self.buyer)
        release_escrow(self.escrow.pk, payout)
        self.escrow.refresh_from_db()
        self.assertEqual(self.escrow.commission_rate, Decimal('0.05'))
        self.assertEqual(self.escrow.commission_amount, Decimal('50.00'))
        self.assertEqual(self.escrow.payout_amount, Decimal('950.00'))
        self.assertEqual(self.escrow.gross_amount, Decimal('1000.00'))

    def test_gross_equals_commission_plus_net_on_escrow(self):
        payout = Mock()
        payout.release.return_value = {'reference': 'ref-2', 'status': 'accepted'}
        request_escrow_release(self.escrow.pk, self.buyer)
        release_escrow(self.escrow.pk, payout)
        self.escrow.refresh_from_db()
        self.assertEqual(self.escrow.gross_amount,
                         self.escrow.commission_amount + self.escrow.payout_amount)


    def test_release_synchronizes_order_financial_state(self):
        payout = Mock()
        payout.release.return_value = {'reference': 'sync-ref', 'status': 'accepted'}
        request_escrow_release(self.escrow.pk, self.buyer)
        release_escrow(self.escrow.pk, payout)

        self.order.refresh_from_db()
        self.escrow.refresh_from_db()
        self.assertEqual(self.escrow.status, Escrow.Status.RELEASED)
        self.assertFalse(self.order.funds_held)
        self.assertTrue(self.order.funds_released)
        self.assertEqual(self.order.status, 'completed')
        self.assertEqual(self.order.released_at, self.escrow.released_at)

    def test_each_failed_payout_attempt_is_preserved_in_ledger(self):
        request_escrow_release(self.escrow.pk, self.buyer)
        payout = Mock()
        payout.release.side_effect = RuntimeError('temporary provider outage')

        for _ in range(2):
            with self.assertRaises(PayoutError):
                release_escrow(self.escrow.pk, payout)

        self.assertEqual(
            self.escrow.transactions.filter(
                event_type=EscrowTransaction.EventType.PAYOUT_FAILED
            ).count(),
            2,
        )


# ---------------------------------------------------------------------------
# StaffReleaseTests -- Phase 4
# ---------------------------------------------------------------------------

class StaffReleaseTests(TestCase):
    def setUp(self):
        self.staff  = User.objects.create_user(username='staff_rel', password='p', is_staff=True)
        self.buyer  = User.objects.create_user(username='sr_buyer',  password='p')
        self.seller = User.objects.create_user(username='sr_seller', password='p')
        shop   = Shop.objects.create(seller=self.seller, shop_name='SR Shop')
        advert = Advert.objects.create(shop=shop, seller=self.seller, title='Item', price=Decimal('500.00'))
        self.order = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=advert,
            amount=Decimal('500.00'), status='in_progress', funds_held=True,
        )
        Payment.objects.create(
            user=self.buyer, order=self.order,
            amount=Decimal('500.00'), currency='KES', status=Payment.STATUS_VERIFIED,
        )
        self.escrow = Escrow.objects.create(
            order=self.order, amount=Decimal('500.00'), currency='KES',
            status=Escrow.Status.DISPUTED, funded_at=timezone.now(),
            seller_fulfilled_at=timezone.now(),
        )
        from escrow.services import resolve_escrow_dispute
        resolve_escrow_dispute(self.escrow.pk, 'favor_seller', self.staff.pk)
        self.escrow.refresh_from_db()

    def test_staff_can_release_after_favor_seller(self):
        from escrow.services import staff_release_escrow
        payout = Mock()
        payout.release.return_value = {'reference': 'staff-ref', 'status': 'accepted'}
        staff_release_escrow(self.escrow.pk, self.staff, payout_gateway=payout)
        self.escrow.refresh_from_db()
        self.assertEqual(self.escrow.status, Escrow.Status.RELEASED)
        self.assertIsNotNone(self.escrow.released_at)

    def test_non_staff_cannot_call_staff_release(self):
        from escrow.services import staff_release_escrow
        with self.assertRaises(EscrowTransitionError):
            staff_release_escrow(self.escrow.pk, self.buyer)

    def test_staff_release_without_favor_seller_event_is_rejected(self):
        from escrow.services import staff_release_escrow
        other_order = Order.objects.create(
            buyer=self.buyer, seller=self.seller, advert=self.order.advert,
            amount=Decimal('200.00'), status='in_progress', funds_held=True,
        )
        Payment.objects.create(
            user=self.buyer, order=other_order,
            amount=Decimal('200.00'), currency='KES', status=Payment.STATUS_VERIFIED,
        )
        other_escrow = Escrow.objects.create(
            order=other_order, amount=Decimal('200.00'), currency='KES',
            status=Escrow.Status.FUNDED, funded_at=timezone.now(),
        )
        with self.assertRaises(EscrowTransitionError):
            staff_release_escrow(other_escrow.pk, self.staff)