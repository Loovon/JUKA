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

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from sellers.models import Advert
from .models import Dispute, DisputeEvidence, EscrowTransaction, Order, OrderEvidence

logger = logging.getLogger(__name__)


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
    order = get_object_or_404(Order, id=order_id)
    if request.user not in (order.buyer, order.seller) and not request.user.is_staff:
        return redirect('home')
    evidences = order.evidences.all()
    dispute = getattr(order, 'dispute', None)
    return render(request, 'orders/order_detail.html', {
        'order': order,
        'evidences': evidences,
        'dispute': dispute,
        'is_buyer': request.user == order.buyer,
        'is_seller': request.user == order.seller,
    })


# ─── My Orders ────────────────────────────────────────────────────────────────

@login_required
def my_orders(request):
    bought = Order.objects.filter(buyer=request.user).select_related('advert', 'seller').order_by('-created_at')
    sold = Order.objects.filter(seller=request.user).select_related('advert', 'buyer').order_by('-created_at')
    return render(request, 'orders/my_orders.html', {'bought': bought, 'sold': sold})


# ─── Initiate M-Pesa Payment ──────────────────────────────────────────────────

@login_required
@require_POST
def initiate_payment(request, order_id):
    order = get_object_or_404(Order, id=order_id, buyer=request.user)

    if order.funds_held:
        return JsonResponse({'success': False, 'message': 'Payment already completed.'})

    phone = request.POST.get('phone', '').strip().replace(' ', '').replace('+', '')
    if not phone:
        # Try from user profile
        phone = getattr(request.user, 'phone_number', '') or ''
    if not phone:
        return JsonResponse({'success': False, 'message': 'Please provide your M-Pesa phone number.'}, status=400)

    # Normalise to 2547XXXXXXXX
    if phone.startswith('07') or phone.startswith('01'):
        phone = '254' + phone[1:]
    elif phone.startswith('7') or phone.startswith('1'):
        phone = '254' + phone

    from orders.mpesa import stk_push
    result = stk_push(
        phone_number=phone,
        amount=int(order.amount),
        account_reference=f'JUKA{order.id}',
        description=f'Order #{order.id}',
    )

    if result['success']:
        # Store checkout_request_id for callback matching
        order.seller_notes = result.get('checkout_request_id', '')  # reuse field temporarily
        order.save(update_fields=['seller_notes'])

    return JsonResponse(result)


# ─── M-Pesa Callback (called by Safaricom) ────────────────────────────────────

@csrf_exempt
def mpesa_callback(request):
    """Receive M-Pesa payment confirmation from Safaricom."""
    if request.method != 'POST':
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})

    try:
        data = json.loads(request.body)
        stk = data.get('Body', {}).get('stkCallback', {})
        result_code = stk.get('ResultCode')
        checkout_id = stk.get('CheckoutRequestID', '')

        if result_code == 0:
            # Payment successful — find the order
            order = Order.objects.filter(seller_notes=checkout_id).first()
            if order and not order.funds_held:
                order.funds_held = True
                order.status = 'accepted'
                order.save(update_fields=['funds_held', 'status'])

                # Create escrow transaction record
                metadata = stk.get('CallbackMetadata', {}).get('Item', [])
                mpesa_ref = next((i['Value'] for i in metadata if i['Name'] == 'MpesaReceiptNumber'), '')
                EscrowTransaction.objects.create(
                    order=order,
                    amount=order.amount,
                    transaction_type='hold',
                    status='completed',
                    payment_method='mpesa',
                    payment_reference=mpesa_ref,
                    completed_at=timezone.now(),
                )

                # Notify seller
                from django.core.mail import send_mail
                from django.conf import settings as dj_settings
                try:
                    send_mail(
                        f'New Order #{order.id} — Payment Received',
                        f'Hi {order.seller.first_name or order.seller.username},\n\n'
                        f'Buyer {order.buyer.username} has paid KSh {order.amount} for '
                        f'"{order.advert.title if order.advert else "your listing"}".\n\n'
                        'Log in to JUKA to confirm and fulfil the order.',
                        dj_settings.DEFAULT_FROM_EMAIL,
                        [order.seller.email],
                        fail_silently=True,
                    )
                except Exception:
                    pass

    except Exception as e:
        logger.error(f'M-Pesa callback error: {e}')

    return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})


# ─── Seller accepts order ──────────────────────────────────────────────────────

@login_required
@require_POST
def accept_order(request, order_id):
    order = get_object_or_404(Order, id=order_id, seller=request.user)
    if order.status == 'pending':
        order.status = 'in_progress'
        order.save(update_fields=['status'])
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': True})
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

    if order.status not in ('in_progress', 'accepted'):
        return JsonResponse({'success': False, 'message': 'Order cannot be completed at this stage.'}, status=400)

    order.status = 'completed'
    order.funds_released = True
    order.completed_at = timezone.now()
    order.released_at = timezone.now()
    order.save(update_fields=['status', 'funds_released', 'completed_at', 'released_at'])

    # Update escrow
    tx = EscrowTransaction.objects.filter(order=order, transaction_type='hold').first()
    if tx:
        EscrowTransaction.objects.create(
            order=order, amount=order.amount,
            transaction_type='release', status='completed', completed_at=timezone.now()
        )

    # Email seller
    from django.core.mail import send_mail
    from django.conf import settings as dj_settings
    try:
        send_mail(
            f'Order #{order.id} Completed — Funds Released',
            f'Hi {order.seller.first_name or order.seller.username},\n\n'
            f'The buyer has confirmed delivery of Order #{order.id}. '
            f'KSh {order.amount} has been released to you.\n\nThank you for selling on JUKA!',
            dj_settings.DEFAULT_FROM_EMAIL, [order.seller.email], fail_silently=True,
        )
    except Exception:
        pass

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

    dispute.status = 'resolved'
    dispute.decision = decision
    dispute.resolution = resolution
    dispute.resolved_by = request.user
    dispute.resolved_at = timezone.now()
    dispute.save()

    dispute.order.status = 'completed' if decision == 'favor_seller' else 'cancelled'
    if decision == 'favor_seller':
        dispute.order.funds_released = True
        dispute.order.released_at = timezone.now()
    dispute.order.save()

    return JsonResponse({'success': True, 'message': 'Dispute resolved.'})
