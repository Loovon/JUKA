import json
import logging
import re

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .gateways.flutterwave import PaymentGatewayError
from .models import Payment
from .services import PaymentVerificationError, get_gateway, mark_payment_verified, verify_webhook_signature

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tracking-id hygiene: letters, digits and hyphens, max 64 characters.
# This is input sanitisation only, NOT authentication.
# PesaPal v3 uses UUIDs in practice, but the format check is deliberately
# permissive so a non-UUID value is never silently swallowed — it is
# rejected with 400 and no gateway call.
# ---------------------------------------------------------------------------
_TRACKING_ID_RE = re.compile(r'^[A-Za-z0-9\-]{8,64}$')


def _safe_ip(request):
    """
    Return caller IP for logging metadata ONLY.
    On Render the proxy appends to X-Forwarded-For, so the rightmost entry
    is the most recently set by Render's infrastructure.  However, the full
    proxy chain is unverified in the current deployment configuration, so
    this value must NEVER be used for security decisions.
    """
    xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if xff:
        # Rightmost entry appended by the Render proxy
        return xff.split(',')[-1].strip()
    return request.META.get('REMOTE_ADDR', '')


def _mask(value: str) -> str:
    """Return a masked version of a tracking / reference id for safe logging."""
    if not value:
        return '(empty)'
    if len(value) <= 8:
        return value[:2] + '***'
    return value[:4] + '***' + value[-4:]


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
    # ── Step 1: extract caller IP for logging only ────────────────────────
    caller_ip = _safe_ip(request)

    # ── Step 2: extract parameters from GET or POST ───────────────────────
    tracking_id = (
        request.GET.get('OrderTrackingId')
        or request.GET.get('orderTrackingId')
        or request.POST.get('OrderTrackingId')
        or request.POST.get('orderTrackingId')
        or ''
    ).strip()
    merchant_reference = (
        request.GET.get('OrderMerchantReference')
        or request.GET.get('merchant_reference')
        or request.GET.get('OrderMerchantRef')
        or request.POST.get('OrderMerchantReference')
        or request.POST.get('merchant_reference')
        or ''
    ).strip()

    # ── Step 3: structured log — never log full values, credentials or PII ─
    logger.info(
        'PesaPal IPN received ip=%s tracking_id=%s merchant_ref_present=%s',
        caller_ip,
        _mask(tracking_id),
        bool(merchant_reference),
    )

    # ── Step 4: tracking-id hygiene gate ─────────────────────────────────
    # Permissive: letters, digits, hyphens, max 64 chars.
    # Reject malformed values before any gateway call; no payment state in body.
    if tracking_id and not _TRACKING_ID_RE.match(tracking_id):
        logger.warning(
            'PesaPal IPN rejected malformed tracking_id ip=%s masked=%s',
            caller_ip,
            _mask(tracking_id),
        )
        return JsonResponse({'detail': 'Invalid tracking ID format.'}, status=400)

    if not tracking_id and not merchant_reference:
        return JsonResponse({'detail': 'Invalid PesaPal callback payload.'}, status=400)

    # ── Step 5: payment lookup ────────────────────────────────────────────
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
        logger.warning('PesaPal IPN: payment not found ip=%s', caller_ip)
        return JsonResponse({'detail': 'Payment not found.'}, status=404)

    # ── Step 6: independent verification — no payment state in error body ─
    try:
        verified_data = get_gateway(payment.gateway).verify_transaction(
            tracking_id or merchant_reference
        )
        mark_payment_verified(payment, verified_data)
    except (PaymentVerificationError, PaymentGatewayError) as exc:
        logger.warning('PesaPal IPN verification rejected ip=%s reason=%s', caller_ip, type(exc).__name__)
        return JsonResponse({'detail': 'Payment verification failed.'}, status=400)
    except Exception:
        logger.error('PesaPal IPN unexpected error ip=%s', caller_ip, exc_info=True)
        return JsonResponse({'detail': 'Payment verification failed.'}, status=400)

    # ── Step 7: PesaPal v3 IPN acknowledgement ────────────────────────────
    # Format based on PesaPal v3 SDK community documentation and multiple
    # open-source integrations.  The exact field names below (orderNotificationType,
    # orderTrackingId, orderMerchantReference, status) are consistent across
    # all available reference implementations.  SANDBOX CHECK REQUIRED: verify
    # that a live IPN delivery accepts this JSON body and does not retry.
    return JsonResponse({
        'orderNotificationType': request.GET.get('OrderNotificationType', 'IPNCHANGE'),
        'orderTrackingId': tracking_id,
        'orderMerchantReference': merchant_reference,
        'status': 200,
    }, status=200)
