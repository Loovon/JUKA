"""
Orders / Escrow views for JUKA.

Flow:
  1. Buyer creates order from product detail → POST /orders/create/<advert_id>/
  2. Buyer initiates M-Pesa payment → POST /orders/<order_id>/pay/
  3. M-Pesa calls our callback → POST /orders/mpesa/callback/
  4. Seller marks order in-progress → POST /orders/<order_id>/accept/
  5. Seller uploads work/delivery proof → POST /orders/<order_id>/evidence/
  6. Buyer confirms delivery → POST /orders/<order_id>/complete/
  7. Funds released to seller
  8. Either party can raise a dispute → POST /orders/<order_id>/dispute/
"""
import json
import logging
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from sellers.models import Advert
from escrow.models import Escrow
from escrow.services import (
    EscrowTransitionError,
    PayoutError,
    mark_seller_fulfilled,
    open_escrow_dispute,
    release_escrow,
    request_escrow_release,
    resolve_escrow_dispute,
    staff_release_escrow,
)
from payments.gateways.pesapal import PaymentGatewayError
from payments.models import Payment, PaymentEvent
from payments.services import PaymentVerificationError, mark_payment_verified, start_payment
from .models import Dispute, DisputeEvidence, EscrowTransaction, Order, OrderEvidence

logger = logging.getLogger(__name__)


def _reset_seen_for_counterparty(order, acting_user):
    """
    When an order changes state, clear the OTHER party's seen timestamp
    so their badge reappears to prompt them to act.
    Call this after every status transition.
    Acting as buyer → clear seller's seen flag.
    Acting as seller → clear buyer's seen flag.
    Never touches financial/escrow fields.
    """
    if acting_user == order.buyer:
        if order.seller_seen_at is not None:
            Order.objects.filter(pk=order.pk).update(seller_seen_at=None)
    elif acting_user == order.seller:
        if order.buyer_seen_at is not None:
            Order.objects.filter(pk=order.pk).update(buyer_seen_at=None)


# ─── Create Order ─────────────────────────────────────────────────────────────

@login_required
@require_POST
def create_order(request, advert_id):
    advert = get_object_or_404(Advert, id=advert_id, active=True)

    if advert.seller == request.user:
        return JsonResponse({'success': False, 'message': 'You cannot buy your own listing.'}, status=400)

    order = Order.objects.create(
        buyer=request.user,
        seller=advert.seller,
        advert=advert,
        amount=advert.price,
        buyer_notes=request.POST.get('notes', ''),
    )

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': True, 'order_id': order.id, 'redirect': f'/orders/{order.id}/'})
    return redirect('order_detail', order_id=order.id)


# ─── Order Detail ─────────────────────────────────────────────────────────────

@login_required
def order_detail(request, order_id):
    order = get_object_or_404(Order.objects.select_related('buyer', 'seller', 'advert', 'advert__shop').prefetch_related('evidences'), id=order_id)
    if request.user not in (order.buyer, order.seller) and not request.user.is_staff:
        return redirect('home')

    # Mark the order as seen for this user so the badge clears.
    # Only update if not already seen (avoids a write on every page reload).
    now = timezone.now()
    if request.user == order.buyer and order.buyer_seen_at is None:
        order.buyer_seen_at = now
        order.save(update_fields=['buyer_seen_at'])
    elif request.user == order.seller and order.seller_seen_at is None:
        order.seller_seen_at = now
        order.save(update_fields=['seller_seen_at'])

    evidences = order.evidences.all()
    dispute = getattr(order, 'dispute', None)
    escrow = Escrow.objects.filter(order=order).first()
    return render(request, 'orders/order_detail.html', {
        'order': order,
        'evidences': evidences,
        'dispute': dispute,
        'escrow': escrow,
        'is_buyer': request.user == order.buyer,
        'is_seller': request.user == order.seller,
    })


# ─── My Orders ────────────────────────────────────────────────────────────────

@login_required
def my_orders(request):
    now = timezone.now()
    bought = Order.objects.filter(buyer=request.user).select_related('advert', 'advert__shop', 'seller').order_by('-created_at')
    sold   = Order.objects.filter(seller=request.user).select_related('advert', 'advert__shop', 'buyer').order_by('-created_at')

    # Mark all unseen orders as seen for this user when they open the list.
    # Uses bulk update; does not trigger the post_save signal (queryset update).
    Order.objects.filter(buyer=request.user,  buyer_seen_at__isnull=True).update(buyer_seen_at=now)
    Order.objects.filter(seller=request.user, seller_seen_at__isnull=True).update(seller_seen_at=now)
    return render(request, 'orders/my_orders.html', {'bought': bought, 'sold': sold})


# ─── Initiate M-Pesa Payment ──────────────────────────────────────────────────

@login_required
@require_POST
def initiate_payment(request, order_id):
    order = get_object_or_404(Order, id=order_id, buyer=request.user)

    if order.funds_held or order.status != 'pending':
        return JsonResponse({'success': False, 'message': 'This order is not awaiting payment.'}, status=409)


    # ── Terms §4 escrow limits — enforced before any money is taken ──────
    # Minimum: KSh 100  Maximum: KSh 500,000.
    # Daily seller cap (KSh 1,000,000) and KSh 100,000 extra-verification
    # are deferred — see AUDIT_REPORT.md.
    _ESCROW_MIN = Decimal('100')
    _ESCROW_MAX = Decimal('500000')
    if order.amount < _ESCROW_MIN:
        return JsonResponse(
            {'success': False, 'message': 'Escrow orders must be at least KSh 100.'},
            status=400,
        )
    if order.amount > _ESCROW_MAX:
        return JsonResponse(
            {'success': False, 'message': 'Escrow orders cannot exceed KSh 500,000 per transaction.'},
            status=400,
        )
    gateway_name = request.POST.get('gateway', Payment.PAYMENT_GATEWAY_MPESA).strip().lower()
    if gateway_name not in {Payment.PAYMENT_GATEWAY_MPESA, Payment.PAYMENT_GATEWAY_PESAPAL}:
        return JsonResponse({'success': False, 'message': 'Choose M-Pesa or PesaPal.'}, status=400)

    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        payment = Payment.objects.filter(
            order=order,
            user=request.user,
            gateway=gateway_name,
            status=Payment.STATUS_PENDING,
        ).order_by('-created_at').first()
        if payment is None:
            payment = Payment.objects.create(
                order=order,
                user=request.user,
                gateway=gateway_name,
                amount=order.amount,
                currency='KES',
            )
        elif payment.provider_response:
            prior_response = payment.provider_response
            if gateway_name == Payment.PAYMENT_GATEWAY_PESAPAL and prior_response.get('redirect_url'):
                return JsonResponse({'success': True, 'redirect_url': prior_response['redirect_url']})
            if gateway_name == Payment.PAYMENT_GATEWAY_MPESA and prior_response.get('checkout_request_id'):
                return JsonResponse({
                    'success': True,
                    'message': 'Payment request is already in progress. Check your phone to complete it.',
                })

    if gateway_name == Payment.PAYMENT_GATEWAY_PESAPAL:
        callback_url = getattr(settings, 'PESAPAL_CALLBACK_URL', '').strip()
        if not callback_url:
            return JsonResponse({'success': False, 'message': 'PesaPal HTTPS callback URL is not configured.'}, status=503)
        try:
            response = start_payment(payment, callback_url)
        except (PaymentGatewayError, ImproperlyConfigured) as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=503)
        checkout_url = response.get('redirect_url')
        if not checkout_url:
            return JsonResponse({'success': False, 'message': 'PesaPal did not return a checkout URL.'}, status=502)
        return JsonResponse({'success': True, 'redirect_url': checkout_url})

    if order.amount != order.amount.to_integral_value():
        return JsonResponse({'success': False, 'message': 'M-Pesa checkout requires a whole-shilling order amount.'}, status=400)

    phone = request.POST.get('phone', '').strip().replace(' ', '').replace('+', '')
    if not phone:
        phone = getattr(request.user, 'phone_number', '') or ''

    from orders.mpesa import stk_push
    result = stk_push(
        phone_number=phone,
        amount=int(order.amount),
        account_reference=str(payment.provider_reference),
        description=f'Order #{order.id}',
    )

    if result['success']:
        payment.provider_response = result
        payment.save(update_fields=['provider_response', 'updated_at'])
    else:
        payment.status = Payment.STATUS_FAILED
        payment.provider_response = {'message': result.get('message', 'M-Pesa request failed.')}
        payment.save(update_fields=['status', 'provider_response', 'updated_at'])

    return JsonResponse(result)


# ─── M-Pesa Callback (called by Safaricom) ────────────────────────────────────

@csrf_exempt
def mpesa_callback(request):
    """Verify M-Pesa callbacks against the server-side Daraja transaction query."""
    if request.method != 'POST':
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})

    try:
        data = json.loads(request.body)
        stk = data.get('Body', {}).get('stkCallback', {})
        try:
            result_code = int(stk.get('ResultCode'))
        except (TypeError, ValueError):
            return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Invalid provider result code'}, status=400)
        checkout_id = stk.get('CheckoutRequestID', '')
        if not checkout_id:
            return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Missing checkout reference'}, status=400)
        payment = Payment.objects.filter(
            gateway=Payment.PAYMENT_GATEWAY_MPESA,
            provider_response__checkout_request_id=checkout_id,
        ).select_related('order').first()
        if payment is None:
            return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Payment not found'}, status=404)

        if result_code != 0:
            if payment.status == Payment.STATUS_PENDING:
                payment.status = Payment.STATUS_FAILED
                payment.save(update_fields=['status', 'updated_at'])
                PaymentEvent.objects.get_or_create(
                    payment=payment,
                    event_type='payment_failed',
                    defaults={'payload': {'result_code': result_code, 'checkout_request_id': checkout_id}},
                )
            return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})

        from orders.mpesa import verify_stk_push
        verification = verify_stk_push(checkout_id)
        if not verification.get('success') or not verification.get('paid'):
            return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Transaction verification is pending'}, status=503)

        metadata_items = stk.get('CallbackMetadata', {}).get('Item', [])
        metadata = {item.get('Name'): item.get('Value') for item in metadata_items if isinstance(item, dict)}
        try:
            callback_amount = Decimal(str(metadata['Amount']))
        except (KeyError, InvalidOperation, TypeError):
            return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Invalid payment amount'}, status=400)
        receipt = str(metadata.get('MpesaReceiptNumber') or '').strip()
        if callback_amount != payment.amount or not receipt:
            return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Payment details do not match'}, status=400)

        verified_data = {
            'status': 'completed',
            'merchant_reference': str(payment.provider_reference),
            'amount': str(callback_amount),
            'currency': 'KES',
            'transaction_id': receipt,
            'checkout_request_id': checkout_id,
            'mpesa_receipt_number': receipt,
        }
        mark_payment_verified(payment, verified_data)
    except (json.JSONDecodeError, TypeError, AttributeError) as exc:
        logger.warning('Invalid M-Pesa callback payload: %s', type(exc).__name__)
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Invalid callback payload'}, status=400)
    except (PaymentVerificationError, PaymentGatewayError) as exc:
        logger.warning('M-Pesa verification rejected: %s', str(exc))
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Payment verification failed'}, status=400)

    return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})


# ─── Seller accepts order ──────────────────────────────────────────────────────

@login_required
@require_POST
def accept_order(request, order_id):
    order = get_object_or_404(Order, id=order_id, seller=request.user)
    if order.status == 'accepted' and order.funds_held:
        order.status = 'in_progress'
        order.save(update_fields=['status'])
        # Buyer's badge should reappear: seller moved the order forward
        _reset_seen_for_counterparty(order, request.user)
    else:
        return JsonResponse({'success': False, 'message': 'Only paid orders can be accepted.'}, status=400)
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': True})
    return redirect('order_detail', order_id=order.id)


@login_required
@require_POST
def fulfill_order(request, order_id):
    order = get_object_or_404(Order, id=order_id, seller=request.user)
    if order.status != 'in_progress':
        return JsonResponse({'success': False, 'message': 'Accept the paid order before marking it fulfilled.'}, status=400)
    try:
        escrow = Escrow.objects.get(order=order)
        mark_seller_fulfilled(escrow.pk, request.user)
    except (Escrow.DoesNotExist, EscrowTransitionError) as exc:
        return JsonResponse({'success': False, 'message': str(exc)}, status=400)
    # Buyer's badge should reappear: seller has fulfilled the order
    _reset_seen_for_counterparty(order, request.user)
    return redirect('order_detail', order_id=order.id)


# ─── Upload Evidence ──────────────────────────────────────────────────────────

@login_required
@require_POST
def upload_evidence(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    if request.user not in (order.buyer, order.seller):
        return JsonResponse({'success': False, 'message': 'Unauthorized'}, status=403)

    evidence_type = request.POST.get('evidence_type', 'payment_proof')
    description = request.POST.get('description', '')
    file = request.FILES.get('file')

    if not file:
        return JsonResponse({'success': False, 'message': 'No file uploaded.'}, status=400)

    OrderEvidence.objects.create(
        order=order, uploaded_by=request.user,
        evidence_type=evidence_type, description=description, file=file
    )

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': True, 'message': 'Evidence uploaded.'})
    return redirect('order_detail', order_id=order.id)


# ─── Buyer confirms delivery → release funds ──────────────────────────────────

@login_required
@require_POST
def complete_order(request, order_id):
    order = get_object_or_404(Order, id=order_id, buyer=request.user)

    # Phase 3 fix: require exactly 'in_progress' + funds_held.
    # 'accepted' means seller has not yet accepted the paid order (in_progress);
    # allowing release from 'accepted' bypasses the fulfillment requirement.
    if order.status != 'in_progress' or not order.funds_held:
        return JsonResponse(
            {'success': False,
             'message': 'Only paid orders that are in progress can be completed.'},
            status=400,
        )

    try:
        escrow = Escrow.objects.get(order=order)
        request_escrow_release(escrow.pk, request.user)
        release_escrow(escrow.pk)
    except Escrow.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'This order has no funded escrow.'}, status=409)
    except EscrowTransitionError as exc:
        # Catch service errors including unfulfilled order — never let these become a 500.
        msg = str(exc)
        if 'seller must fulfill' in msg.lower() or 'fulfilled' in msg.lower():
            msg = 'The seller must mark the order fulfilled before you can confirm delivery.'
        return JsonResponse({'success': False, 'message': msg}, status=400)
    except PayoutError as exc:
        message = f'{exc} Your funds remain protected in escrow.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'message': message}, status=503)
        messages.warning(request, message)
        return redirect('order_detail', order_id=order.id)

    order.status = 'completed'
    order.funds_released = True
    order.completed_at = timezone.now()
    order.released_at = timezone.now()
    order.save(update_fields=['status', 'funds_released', 'completed_at', 'released_at'])

    # Email seller
    from JUKA.email import send_mail
    from django.conf import settings as dj_settings
    try:
        send_mail(
            f'Order #{order.id} Completed — Funds Released',
            f'Hi {order.seller.first_name or order.seller.username},\n\n'
            f'The buyer has confirmed delivery of Order #{order.id}. '
            f'The payout provider has confirmed release of KSh {order.amount}.\n\nThank you for selling on JUKA!',
            dj_settings.DEFAULT_FROM_EMAIL, [order.seller.email], fail_silently=False,
        )
    except Exception:
        logger.exception("Failed to send order-completed email for order_id=%s", order.pk)

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': True, 'message': 'Order completed. Funds released to seller.'})
    return redirect('order_detail', order_id=order.id)


# ─── Raise Dispute ────────────────────────────────────────────────────────────

@login_required
@require_POST
def raise_dispute(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    if request.user not in (order.buyer, order.seller):
        return JsonResponse({'success': False, 'message': 'Unauthorized'}, status=403)

    if hasattr(order, 'dispute'):
        return JsonResponse({'success': False, 'message': 'Dispute already raised.'}, status=400)

    reason = request.POST.get('reason', '').strip()
    description = request.POST.get('description', '').strip()
    if not reason or not description:
        return JsonResponse({'success': False, 'message': 'Reason and description required.'}, status=400)

    escrow = Escrow.objects.filter(order=order).first()
    if escrow:
        try:
            open_escrow_dispute(escrow.pk, reason=f'{reason}: {description}')
        except EscrowTransitionError as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=400)

    Dispute.objects.create(
        order=order, initiated_by=request.user,
        reason=reason, description=description,
    )
    order.status = 'disputed'
    order.save(update_fields=['status'])

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': True, 'message': 'Dispute submitted. Our team will review within 24 hours.'})
    return redirect('order_detail', order_id=order.id)


# ─── Admin dispute center ─────────────────────────────────────────────────────

@login_required
def admin_disputes(request):
    if not request.user.is_staff:
        return redirect('home')
    disputes = Dispute.objects.select_related('order__buyer', 'order__seller', 'initiated_by').order_by('-created_at')
    return render(request, 'orders/admin_disputes.html', {'disputes': disputes})


@login_required
@require_POST
def resolve_dispute(request, dispute_id):
    if not request.user.is_staff:
        return JsonResponse({'success': False, 'message': 'Unauthorized'}, status=403)

    dispute = get_object_or_404(Dispute, id=dispute_id)
    decision = request.POST.get('decision', '')
    resolution = request.POST.get('resolution', '').strip()

    if decision not in ('refund_buyer', 'favor_seller'):
        return JsonResponse({'success': False, 'message': 'Invalid dispute decision.'}, status=400)

    if dispute.status == 'resolved':
        return JsonResponse({'success': False, 'message': 'This dispute has already been resolved.'}, status=409)

    # Phase 3 fix: wrap dispute, order and escrow updates in one transaction
    # so a failure leaves nothing half-updated.
    try:
        with transaction.atomic():
            escrow = Escrow.objects.filter(order=dispute.order).first()

            if escrow is not None:
                # This transitions DISPUTED → REFUNDED or DISPUTED → FUNDED.
                # For refund_buyer: records manual_refund_required, no money moves.
                # For favor_seller: restores FUNDED so buyer-release flow can proceed.
                resolve_escrow_dispute(
                    escrow.pk,
                    decision=decision,
                    resolved_by_id=request.user.pk,
                    refund_reference=f'dispute-{dispute.pk}-staff-{request.user.pk}',
                )
            else:
                logger.warning(
                    'resolve_dispute: no escrow for order %s (dispute %s)',
                    dispute.order_id, dispute.pk,
                )

            dispute.status = 'resolved'
            dispute.decision = decision
            dispute.resolution = resolution
            dispute.resolved_by = request.user
            dispute.resolved_at = timezone.now()
            dispute.save()

            # Order status after resolution:
            #   refund_buyer  → 'cancelled' (escrow is REFUNDED, payout blocked)
            #   favor_seller  → 'in_progress' (escrow is FUNDED, release flow resumes)
            if decision == 'favor_seller':
                dispute.order.status = 'in_progress'
            else:
                dispute.order.status = 'cancelled'
            dispute.order.save(update_fields=['status'])

    except EscrowTransitionError as exc:
        return JsonResponse({'success': False, 'message': str(exc)}, status=409)

    # Message to staff: do NOT say 'refunded' or imply money moved.
    if decision == 'refund_buyer':
        msg = 'Dispute resolved. Refund approved and being processed. Manual refund to buyer required.'
    else:
        msg = 'Dispute resolved in favour of seller. Escrow unlocked; the seller is not paid until release is completed.'
    return JsonResponse({'success': True, 'message': msg})



# ─── Staff-only post-dispute release (favor_seller) ──────────────────────────

@login_required
@require_POST
def staff_escrow_release(request, escrow_id):
    """
    Staff-only release for escrows unlocked after a favor_seller dispute resolution.
    The buyer and seller can never call this — is_staff enforced in staff_release_escrow().
    """
    if not request.user.is_staff:
        return JsonResponse({'success': False, 'message': 'Unauthorized.'}, status=403)
    escrow = get_object_or_404(Escrow, pk=escrow_id)
    try:
        staff_release_escrow(escrow.pk, request.user)
    except EscrowTransitionError as exc:
        return JsonResponse({'success': False, 'message': str(exc)}, status=400)
    except PayoutError as exc:
        return JsonResponse({'success': False, 'message': str(exc)}, status=503)
    return JsonResponse({'success': True, 'message': 'Escrow released by staff.'})