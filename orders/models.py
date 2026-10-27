# orders/models.py
from django.db import models
from django.conf import settings
from sellers.models import Advert
from django.db.models import Q, Sum


class Order(models.Model):
    """Escrow Order - tracks transactions between buyers and sellers"""
    ORDER_STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('accepted', 'Accepted by Seller'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('disputed', 'Disputed'),
        ('cancelled', 'Cancelled'),
    )
    
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='orders_as_buyer')
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='orders_as_seller')
    advert = models.ForeignKey(Advert, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders')
    
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=ORDER_STATUS_CHOICES, default='pending')
    
    buyer_notes = models.TextField(blank=True)
    seller_notes = models.TextField(blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    # Escrow
    funds_held = models.BooleanField(default=False)
    funds_released = models.BooleanField(default=False)
    released_at = models.DateTimeField(null=True, blank=True)

    # "Seen" tracking — set when the buyer/seller opens order detail.
    # Null means never seen since the last status change.
    # These are additive, nullable fields; they never alter financial data.
    buyer_seen_at  = models.DateTimeField(null=True, blank=True, db_index=False)
    seller_seen_at = models.DateTimeField(null=True, blank=True, db_index=False)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['buyer', '-created_at']),
            models.Index(fields=['seller', '-created_at']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"Order #{self.id} - {self.buyer.username} to {self.seller.username}"


class EscrowTransaction(models.Model):
    """Track escrow fund movement"""
    TRANSACTION_TYPE_CHOICES = (
        ('hold', 'Funds Held'),
        ('release', 'Funds Released'),
        ('refund', 'Refund to Buyer'),
        ('chargeback', 'Chargeback'),
    )
    
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='escrow_transaction')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPE_CHOICES)
    status = models.CharField(max_length=20, choices=[('pending', 'Pending'), ('completed', 'Completed'), ('failed', 'Failed')], default='pending')
    
    payment_method = models.CharField(max_length=50, blank=True)  # mpesa, bank, etc.
    payment_reference = models.CharField(max_length=255, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Escrow {self.transaction_type} for Order #{self.order.id}"


class OrderEvidence(models.Model):
    """Upload payment proof, delivery proof, work proof, etc."""
    EVIDENCE_TYPE_CHOICES = (
        ('payment_proof', 'Payment Proof'),
        ('delivery_proof', 'Delivery Proof'),
        ('work_proof', 'Work Completion Proof'),
        ('inspection', 'Inspection Report'),
    )
    
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='evidences')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    evidence_type = models.CharField(max_length=20, choices=EVIDENCE_TYPE_CHOICES)
    
    file = models.FileField(upload_to='order_evidence/')
    description = models.TextField(blank=True)
    
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at']

    def __str__(self):
        return f"{self.evidence_type} for Order #{self.order.id}"


class Dispute(models.Model):
    """Dispute resolution tracking"""
    DISPUTE_STATUS_CHOICES = (
        ('open', 'Open'),
        ('under_review', 'Under Review'),
        ('resolved', 'Resolved'),
        ('escalated', 'Escalated'),
    )
    
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='dispute')
    initiated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='disputes_initiated')
    
    reason = models.CharField(max_length=255)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=DISPUTE_STATUS_CHOICES, default='open')
    
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    
    # Resolution
    resolution = models.TextField(blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='disputes_resolved')
    decision = models.CharField(max_length=50, choices=[
        ('refund_buyer', 'Refund Buyer'),
        ('favor_seller', 'Favor Seller'),
        ('partial_refund', 'Partial Refund'),
        ('split_50', '50/50 Split'),
    ], blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Dispute for Order #{self.order.id}"


class DisputeEvidence(models.Model):
    """Evidence submitted for dispute resolution"""
    dispute = models.ForeignKey(Dispute, on_delete=models.CASCADE, related_name='evidence_files')
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    
    file = models.FileField(upload_to='dispute_evidence/')
    description = models.TextField()
    
    submitted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Evidence for Dispute #{self.dispute.id}"

