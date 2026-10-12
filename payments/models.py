import uuid

from django.conf import settings
from django.db import models


class Payment(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_VERIFIED = 'verified'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_VERIFIED, 'Verified'),
        (STATUS_FAILED, 'Failed'),
    ]

    PAYMENT_GATEWAY_FLUTTERWAVE = 'flutterwave'
    PAYMENT_GATEWAY_PESAPAL = 'pesapal'
    PAYMENT_GATEWAY_MPESA = 'mpesa'
    PAYMENT_GATEWAY_CHOICES = [
        (PAYMENT_GATEWAY_FLUTTERWAVE, 'Flutterwave'),
        (PAYMENT_GATEWAY_PESAPAL, 'Pesapal'),
        (PAYMENT_GATEWAY_MPESA, 'M-Pesa'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='payments')
    order = models.ForeignKey('orders.Order', on_delete=models.SET_NULL, null=True, blank=True, related_name='payments')
    gateway = models.CharField(max_length=32, choices=PAYMENT_GATEWAY_CHOICES, default=PAYMENT_GATEWAY_FLUTTERWAVE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=8, default='KES')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    provider_reference = models.CharField(max_length=255, default=uuid.uuid4, unique=True)
    provider_response = models.JSONField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user} - {self.amount} {self.currency} ({self.status})'


class PaymentEvent(models.Model):
    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name='events')
    event_type = models.CharField(max_length=50)
    payload = models.JSONField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['payment', 'event_type'], name='unique_payment_event_type'),
        ]

    def __str__(self):
        return f'{self.payment_id}::{self.event_type}'
