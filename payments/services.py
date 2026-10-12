import base64
import hashlib
import hmac
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction

from escrow.models import EscrowTransaction
from escrow.services import fund_escrow_for_order
from orders.models import Order
from .gateways.flutterwave import FlutterwaveGateway
from .gateways.pesapal import PesaPalGateway
from .models import Payment, PaymentEvent


class PaymentVerificationError(Exception):
    pass


def get_gateway(gateway_name='flutterwave'):
    if gateway_name == Payment.PAYMENT_GATEWAY_FLUTTERWAVE:
        return FlutterwaveGateway()
    if gateway_name == Payment.PAYMENT_GATEWAY_PESAPAL:
        return PesaPalGateway()
    raise ValueError(f'Unsupported payment gateway: {gateway_name}')


def start_payment(payment, redirect_url):
    gateway = get_gateway(payment.gateway)
    response = gateway.initialize_payment(payment, redirect_url)
    payment.provider_response = response
    payment.save(update_fields=['provider_response', 'updated_at'])
    return response


def verify_webhook_signature(raw_body, signature):
    secret_hash = getattr(settings, 'FLUTTERWAVE_SECRET_HASH', '')
    if not secret_hash or not signature:
        return False
    digest = hmac.new(secret_hash.encode('utf-8'), raw_body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode('ascii')
    return hmac.compare_digest(expected, signature)


def mark_payment_verified(payment, verified_data):
    data = verified_data.get('data', verified_data)
    provider_status = str(data.get('status') or '').lower()
    if provider_status not in {'successful', 'success', 'completed'}:
        raise PaymentVerificationError('Provider has not marked the transaction successful.')

    expected_reference = str(payment.provider_reference)
    actual_reference = (
        data.get('tx_ref')
        or data.get('merchant_reference')
        or data.get('reference')
        or data.get('OrderMerchantReference')
        or data.get('merchantRef')
        or ''
    )
    if str(actual_reference) != expected_reference:
        raise PaymentVerificationError('Transaction reference does not match.')

    try:
        amount = Decimal(str(data['amount']))
    except (KeyError, InvalidOperation, TypeError):
        raise PaymentVerificationError('Provider returned an invalid amount.')

    if amount != payment.amount:
        raise PaymentVerificationError('Transaction amount does not match.')
    if str(data.get('currency', payment.currency)).upper() != payment.currency.upper():
        raise PaymentVerificationError('Transaction currency does not match.')

    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.status == Payment.STATUS_VERIFIED:
            return payment
        if payment.status != Payment.STATUS_PENDING:
            raise PaymentVerificationError('Payment is not pending.')

        order = None
        if payment.order_id:
            order = Order.objects.select_for_update().get(pk=payment.order_id)
            if order.buyer_id != payment.user_id:
                raise PaymentVerificationError('Payment buyer does not match the order buyer.')
            if Decimal(str(order.amount)) != payment.amount:
                raise PaymentVerificationError('Payment amount does not match the order total.')
            if getattr(order, 'currency', payment.currency).upper() != payment.currency.upper():
                raise PaymentVerificationError('Payment currency does not match the order currency.')
            if order.status not in {'pending', 'accepted'}:
                raise PaymentVerificationError('Order is not awaiting payment.')

        payment.status = Payment.STATUS_VERIFIED
        payment.provider_response = verified_data
        payment.save(update_fields=['status', 'provider_response', 'updated_at'])
        PaymentEvent.objects.get_or_create(
            payment=payment,
            event_type='payment_verified',
            defaults={'payload': verified_data},
        )

        if order:
            order.funds_held = True
            order.status = 'accepted'
            order.save(update_fields=['status', 'funds_held', 'updated_at'])
            escrow = fund_escrow_for_order(order)
            EscrowTransaction.objects.get_or_create(
                escrow=escrow,
                event_type=EscrowTransaction.EventType.PAYMENT_VERIFIED,
                defaults={'payload': {'payment_id': payment.pk}},
            )
    return payment
