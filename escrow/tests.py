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
