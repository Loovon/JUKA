from django.contrib import admin
from .models import Order, EscrowTransaction, OrderEvidence, Dispute, DisputeEvidence


class EscrowTransactionInline(admin.TabularInline):
    model = EscrowTransaction
    extra = 0
    readonly_fields = ('created_at', 'completed_at')


class OrderEvidenceInline(admin.TabularInline):
    model = OrderEvidence
    extra = 1
    readonly_fields = ('uploaded_at',)


class OrderAdmin(admin.ModelAdmin):
    inlines = [EscrowTransactionInline, OrderEvidenceInline]
    list_display = ('id', 'buyer', 'seller', 'amount', 'status', 'funds_held', 'created_at')
    list_filter = ('status', 'funds_held', 'funds_released', 'created_at')
    search_fields = ('buyer__username', 'seller__username', 'advert__title')
    readonly_fields = ('created_at', 'updated_at', 'completed_at', 'released_at')
    fieldsets = (
        ('Order Details', {'fields': ('buyer', 'seller', 'advert', 'amount', 'status')}),
        ('Notes', {'fields': ('buyer_notes', 'seller_notes')}),
        ('Escrow', {'fields': ('funds_held', 'funds_released', 'released_at')}),
        ('Timeline', {'fields': ('created_at', 'updated_at', 'completed_at')}),
    )
    date_hierarchy = 'created_at'


admin.site.register(Order, OrderAdmin)


class EscrowTransactionAdmin(admin.ModelAdmin):
    list_display = ('id', 'order', 'amount', 'transaction_type', 'status', 'created_at')
    list_filter = ('transaction_type', 'status', 'created_at')
    search_fields = ('order__id', 'payment_reference')
    readonly_fields = ('created_at', 'completed_at')
    fieldsets = (
        ('Transaction', {'fields': ('order', 'amount', 'transaction_type', 'status')}),
        ('Payment', {'fields': ('payment_method', 'payment_reference')}),
        ('Timeline', {'fields': ('created_at', 'completed_at')}),
    )


admin.site.register(EscrowTransaction, EscrowTransactionAdmin)


class OrderEvidenceAdmin(admin.ModelAdmin):
    list_display = ('order', 'evidence_type', 'uploaded_by', 'uploaded_at')
    list_filter = ('evidence_type', 'uploaded_at')
    search_fields = ('order__id', 'uploaded_by__username')
    readonly_fields = ('uploaded_at',)


admin.site.register(OrderEvidence, OrderEvidenceAdmin)


class DisputeEvidenceInline(admin.TabularInline):
    model = DisputeEvidence
    extra = 1
    readonly_fields = ('submitted_at',)


class DisputeAdmin(admin.ModelAdmin):
    inlines = [DisputeEvidenceInline]
    list_display = ('id', 'order', 'initiated_by', 'status', 'decision', 'created_at', 'resolved_at')
    list_filter = ('status', 'decision', 'created_at')
    search_fields = ('order__id', 'initiated_by__username', 'reason')
    readonly_fields = ('created_at', 'resolved_at')
    fieldsets = (
        ('Dispute', {'fields': ('order', 'initiated_by', 'reason', 'description', 'status')}),
        ('Resolution', {'fields': ('resolution', 'resolved_by', 'decision', 'resolved_at')}),
        ('Timeline', {'fields': ('created_at',)}),
    )
    actions = ['mark_as_open', 'mark_under_review', 'mark_as_resolved']
    
    def mark_as_open(self, request, queryset):
        queryset.update(status='open')
    mark_as_open.short_description = "Mark as Open"
    
    def mark_under_review(self, request, queryset):
        queryset.update(status='under_review')
    mark_under_review.short_description = "Mark as Under Review"
    
    def mark_as_resolved(self, request, queryset):
        from django.utils import timezone
        queryset.update(status='resolved', resolved_at=timezone.now(), resolved_by=request.user)
    mark_as_resolved.short_description = "Mark as Resolved"


admin.site.register(Dispute, DisputeAdmin)


class DisputeEvidenceAdmin(admin.ModelAdmin):
    list_display = ('dispute', 'submitted_by', 'submitted_at')
    list_filter = ('submitted_at',)
    search_fields = ('dispute__id', 'submitted_by__username')
    readonly_fields = ('submitted_at',)


admin.site.register(DisputeEvidence, DisputeEvidenceAdmin)

