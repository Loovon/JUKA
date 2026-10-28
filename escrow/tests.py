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

