import json

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .gateways.flutterwave import PaymentGatewayError
from .models import Payment
from .services import PaymentVerificationError, get_gateway, mark_payment_verified, verify_webhook_signature


@csrf_exempt
@require_POST
def flutterwave_webhook(request):
    signature = request.headers.get('flutterwave-signature', '')
    if not verify_webhook_signature(request.body, signature):
        return HttpResponse(status=401)

    try:
        payload = json.loads(request.body)
        transaction_id = payload['data']['id']
        tx_ref = payload['data']['tx_ref']
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({'detail': 'Invalid webhook payload.'}, status=400)

    payment = Payment.objects.filter(
        gateway=Payment.PAYMENT_GATEWAY_FLUTTERWAVE,
        provider_reference=tx_ref,
    ).first()
    if payment is None:
        return JsonResponse({'detail': 'Payment not found.'}, status=404)

    try:
        verified_data = get_gateway(payment.gateway).verify_transaction(transaction_id)
        mark_payment_verified(payment, verified_data)
    except (PaymentGatewayError, PaymentVerificationError) as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    return HttpResponse(status=200)


@csrf_exempt
def pesapal_callback(request):
    tracking_id = (
        request.GET.get('OrderTrackingId')
        or request.GET.get('orderTrackingId')
        or request.POST.get('OrderTrackingId')
        or request.POST.get('orderTrackingId')
        or ''
    )
    merchant_reference = (
        request.GET.get('OrderMerchantReference')
        or request.GET.get('merchant_reference')
        or request.GET.get('OrderMerchantRef')
        or request.POST.get('OrderMerchantReference')
        or request.POST.get('merchant_reference')
        or ''
    )
    if not tracking_id and not merchant_reference:
        return JsonResponse({'detail': 'Invalid PesaPal callback payload.'}, status=400)

    payment = None
    if merchant_reference:
        payment = Payment.objects.filter(
            gateway=Payment.PAYMENT_GATEWAY_PESAPAL,
            provider_reference=merchant_reference,
        ).first()
    if payment is None and tracking_id:
        payment = Payment.objects.filter(
            gateway=Payment.PAYMENT_GATEWAY_PESAPAL,
            provider_response__icontains=tracking_id,
        ).first()
    if payment is None:
        return JsonResponse({'detail': 'Payment not found.'}, status=404)

    try:
        verified_data = get_gateway(payment.gateway).verify_transaction(tracking_id or merchant_reference)
        mark_payment_verified(payment, verified_data)
    except (PaymentGatewayError, PaymentVerificationError) as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    return HttpResponse(status=200)
