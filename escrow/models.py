from django.db import models


class Escrow(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        FUNDED = 'funded', 'Funded'
        RELEASE_REQUESTED = 'release_requested', 'Release requested'
        RELEASED = 'released', 'Released'
        DISPUTED = 'disputed', 'Disputed'
        REFUNDED = 'refunded', 'Refunded'
        CANCELLED = 'cancelled', 'Cancelled'

    order = models.OneToOneField('orders.Order', on_delete=models.PROTECT, related_name='escrow')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=8)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    funded_at = models.DateTimeField(blank=True, null=True)
    seller_fulfilled_at = models.DateTimeField(blank=True, null=True)
    release_requested_at = models.DateTimeField(blank=True, null=True)
    released_at = models.DateTimeField(blank=True, null=True)
    refunded_at = models.DateTimeField(blank=True, null=True)
    payout_reference = models.CharField(max_length=255, blank=True)
    # Commission fields — populated at release time by escrow/commission.py
    gross_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text='Buyer payment amount before commission.',
    )
    commission_rate = models.DecimalField(
        max_digits=5, decimal_places=4, null=True, blank=True,
        help_text='Commission rate applied at release (e.g. 0.0800).',
    )
    commission_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text='Platform commission deducted at release.',
    )
    payout_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text='Net seller payout after commission.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Escrow {self.pk} for order {self.order_id}: {self.status}'


class EscrowTransaction(models.Model):
    class EventType(models.TextChoices):
        PAYMENT_VERIFIED = 'payment_verified', 'Payment verified'
        ESCROW_FUNDED = 'escrow_funded', 'Escrow funded'
        SELLER_FULFILLED = 'seller_fulfilled', 'Seller fulfilled'
        RELEASE_REQUESTED = 'release_requested', 'Release requested'
        ESCROW_RELEASED = 'escrow_released', 'Escrow released'
        REFUND_REQUESTED = 'refund_requested', 'Refund request'
        ESCROW_REFUNDED = 'escrow_refunded', 'Escrow refunded'
        DISPUTE_OPENED = 'dispute_opened', 'Dispute opened'
        DISPUTE_RESOLVED = 'dispute_resolved', 'Dispute resolved'
        PAYOUT_FAILED = 'payout_failed', 'Payout failed'

    escrow = models.ForeignKey(Escrow, on_delete=models.CASCADE, related_name='transactions')
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    payload = models.JSONField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['escrow', 'event_type'], name='unique_escrow_event_type'),
        ]

    def __str__(self):
        return f'{self.escrow_id}: {self.event_type}'
