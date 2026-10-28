from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from orders.models import Order
from .models import Escrow, EscrowTransaction
from .payouts.sandbox import SandboxPayoutGateway


class EscrowTransitionError(Exception):
    pass


class PayoutError(Exception):
    pass


def get_payout_gateway():
    if getattr(settings, 'ESCROW_PAYOUT_MODE', 'disabled') == 'sandbox':
        return SandboxPayoutGateway()
    raise PayoutError('No live payout gateway is configured; escrow remains held.')


def _record_event(escrow, event_type, payload=None):
    EscrowTransaction.objects.get_or_create(
        escrow=escrow,
        event_type=event_type,
        defaults={'payload': payload},
    )


def fund_escrow_for_order(order):
    if not getattr(order, 'funds_held', False):
        raise EscrowTransitionError('Verified payment is required before funding escrow.')

    order_amount = Decimal(str(getattr(order, 'amount', getattr(order, 'total_amount', '0'))))
    order_currency = getattr(order, 'currency', 'KES')

    escrow, created = Escrow.objects.get_or_create(
        order=order,
        defaults={
            'amount': order_amount,
            'currency': order_currency,
            'status': Escrow.Status.PENDING,
        },
    )

    if escrow.status == Escrow.Status.PENDING:
        escrow.amount = order_amount
        escrow.currency = order_currency
        escrow.status = Escrow.Status.FUNDED
        escrow.funded_at = timezone.now()
        escrow.save(update_fields=['amount', 'currency', 'status', 'funded_at', 'updated_at'])
        _record_event(escrow, EscrowTransaction.EventType.ESCROW_FUNDED)
    elif escrow.status != Escrow.Status.FUNDED:
        raise EscrowTransitionError('Existing escrow is not eligible for funding.')

    return escrow


def mark_seller_fulfilled(escrow_id, seller):
    with transaction.atomic():
        escrow = Escrow.objects.select_for_update().select_related('order').get(pk=escrow_id)
        if escrow.status != Escrow.Status.FUNDED:
            raise EscrowTransitionError('Only funded escrow can be marked fulfilled.')
        if escrow.order.seller_id != seller.pk:
            raise EscrowTransitionError('Only the order seller can mark it fulfilled.')
        if escrow.seller_fulfilled_at is None:
            escrow.seller_fulfilled_at = timezone.now()
            escrow.save(update_fields=['seller_fulfilled_at', 'updated_at'])
            _record_event(escrow, EscrowTransaction.EventType.SELLER_FULFILLED)
    return escrow


def request_escrow_release(escrow_id, buyer):
    with transaction.atomic():
        escrow = Escrow.objects.select_for_update().select_related('order').get(pk=escrow_id)
        if escrow.order.buyer_id != buyer.pk:
            raise EscrowTransitionError('Only the order buyer can request release.')
        if escrow.status == Escrow.Status.RELEASE_REQUESTED:
            return escrow
        if escrow.status != Escrow.Status.FUNDED:
            raise EscrowTransitionError('Only funded escrow can request release.')
        if escrow.seller_fulfilled_at is None:
            raise EscrowTransitionError('Seller must fulfill the order before buyer confirmation.')
        escrow.status = Escrow.Status.RELEASE_REQUESTED
        escrow.release_requested_at = timezone.now()
        escrow.save(update_fields=['status', 'release_requested_at', 'updated_at'])
        _record_event(escrow, EscrowTransaction.EventType.RELEASE_REQUESTED)
    return escrow


def release_escrow(escrow_id, payout_gateway=None):
    payout_gateway = payout_gateway or get_payout_gateway()
    try:
        with transaction.atomic():
            escrow = Escrow.objects.select_for_update().select_related('order').get(pk=escrow_id)
            if escrow.status == Escrow.Status.RELEASED:
                return escrow
            if escrow.status != Escrow.Status.RELEASE_REQUESTED:
                raise EscrowTransitionError('Escrow must have a release request before payout.')
            if not escrow.order.funds_held or not escrow.order.payments.filter(status='verified').exists():
                raise EscrowTransitionError('A verified payment is required before payout.')
            if escrow.order.status not in {'accepted', 'in_progress', 'completed'} or escrow.seller_fulfilled_at is None:
                raise EscrowTransitionError('Paid and fulfilled order is required for payout.')

            idempotency_key = f'escrow-release-{escrow.pk}'
            try:
                result = payout_gateway.release(escrow, idempotency_key=idempotency_key)
            except Exception as exc:
                raise PayoutError('Payout gateway failed.') from exc
            if not isinstance(result, dict) or result.get('status') not in ('accepted', 'success') or not result.get('reference'):
                raise PayoutError('Payout gateway did not confirm the payout.')

            escrow.status = Escrow.Status.RELEASED
            escrow.released_at = timezone.now()
            escrow.payout_reference = str(result['reference'])
            escrow.save(update_fields=['status', 'released_at', 'payout_reference', 'updated_at'])
            _record_event(escrow, EscrowTransaction.EventType.ESCROW_RELEASED, result)
            return escrow
    except PayoutError as exc:
        with transaction.atomic():
            escrow = Escrow.objects.filter(pk=escrow_id).first()
            if escrow:
                _record_event(escrow, EscrowTransaction.EventType.PAYOUT_FAILED, {'error': str(exc)})
        raise


def mark_escrow_refunded(escrow_id, refund_reference=''):
    with transaction.atomic():
        escrow = Escrow.objects.select_for_update().get(pk=escrow_id)
        if escrow.status == Escrow.Status.REFUNDED:
            return escrow
        if escrow.status not in (Escrow.Status.FUNDED, Escrow.Status.RELEASE_REQUESTED, Escrow.Status.DISPUTED):
            raise EscrowTransitionError('Only unreleased escrow can be refunded.')
        _record_event(escrow, EscrowTransaction.EventType.REFUND_REQUESTED)
        escrow.status = Escrow.Status.REFUNDED
        escrow.refunded_at = timezone.now()
        escrow.save(update_fields=['status', 'refunded_at', 'updated_at'])
        _record_event(
            escrow,
            EscrowTransaction.EventType.ESCROW_REFUNDED,
            {
                'reference': refund_reference,
                # Wording: "approved, being processed" — money has NOT moved.
                # A manual refund to the buyer is required.
                'note': 'Refund approved. Manual refund processing required. Money has not moved.',
                'manual_refund_required': True,
            },
        )
    return escrow


def open_escrow_dispute(escrow_id, reason=''):
    with transaction.atomic():
        escrow = Escrow.objects.select_for_update().get(pk=escrow_id)
        if escrow.status == Escrow.Status.DISPUTED:
            return escrow
        if escrow.status not in (Escrow.Status.FUNDED, Escrow.Status.RELEASE_REQUESTED):
            raise EscrowTransitionError('Only unreleased escrow can be disputed.')
        escrow.status = Escrow.Status.DISPUTED
        escrow.save(update_fields=['status', 'updated_at'])
        _record_event(escrow, EscrowTransaction.EventType.DISPUTE_OPENED, {'reason': reason})
    return escrow


def resolve_escrow_dispute(escrow_id, decision, resolved_by_id, refund_reference=''):
    """
    Resolve a DISPUTED escrow.

    decision='refund_buyer':
        Transitions DISPUTED → REFUNDED.
        Records a manual-refund-required note.  No money moves.
        Blocks any future seller payout on this escrow.

    decision='favor_seller':
        Transitions DISPUTED → FUNDED.
        This restores the escrow to the state it was in before the dispute,
        allowing the normal buyer-release flow (request_escrow_release →
        release_escrow) to proceed.  The seller does NOT receive an automatic
        payout — the buyer must still confirm delivery or the admin must
        trigger the release flow separately.

        NOTE: There is no DISPUTED → RELEASED direct transition in this state
        machine.  A favor_seller decision only unlocks the escrow; it does not
        itself pay the seller.  This is intentional — a separate payout action
        is required after resolution.  See AUDIT_REPORT.md §F13 for the
        payout-adapter gap.

    Raises EscrowTransitionError if the escrow is not in DISPUTED status.
    """
    if decision not in ('refund_buyer', 'favor_seller'):
        raise EscrowTransitionError(f'Unknown dispute decision: {decision!r}')

    with transaction.atomic():
        escrow = Escrow.objects.select_for_update().get(pk=escrow_id)
        if escrow.status != Escrow.Status.DISPUTED:
            raise EscrowTransitionError(
                f'Cannot resolve: escrow is in state {escrow.status!r}, not DISPUTED.'
            )

        if decision == 'refund_buyer':
            _record_event(escrow, EscrowTransaction.EventType.REFUND_REQUESTED)
            escrow.status = Escrow.Status.REFUNDED
            escrow.refunded_at = timezone.now()
            escrow.save(update_fields=['status', 'refunded_at', 'updated_at'])
            _record_event(
                escrow,
                EscrowTransaction.EventType.ESCROW_REFUNDED,
                {
                    'reference': refund_reference,
                    'resolved_by': resolved_by_id,
                    'note': 'Refund approved. Manual refund processing required. Money has not moved.',
                    'manual_refund_required': True,
                },
            )
            _record_event(
                escrow,
                EscrowTransaction.EventType.DISPUTE_RESOLVED,
                {
                    'decision': 'refund_buyer',
                    'resolved_by': resolved_by_id,
                },
            )

        else:  # favor_seller
            # Restore to FUNDED so the buyer-release flow can proceed.
            # No automatic payout — a separate release action is required.
            escrow.status = Escrow.Status.FUNDED
            escrow.save(update_fields=['status', 'updated_at'])
            _record_event(
                escrow,
                EscrowTransaction.EventType.DISPUTE_RESOLVED,
                {
                    'decision': 'favor_seller',
                    'resolved_by': resolved_by_id,
                    'note': (
                        'Dispute resolved in favour of seller. Escrow restored to FUNDED. '
                        'Manual release or buyer confirmation required to pay seller.'
                    ),
                },
            )

    return escrow
