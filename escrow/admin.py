import logging

from django.contrib import admin
from django.utils.html import format_html

from .models import Escrow, EscrowTransaction

logger = logging.getLogger(__name__)


def _masked_destination(escrow):
    try:
        shop = escrow.order.seller.shop
        dest = shop.payment_number or shop.bank_account or ''
        if not dest:
            return 'Not set'
        v = dest.strip()
        if len(v) <= 5:
            return v[:2] + '***'
        return v[:2] + '****' + v[-3:]
    except Exception:
        return 'N/A'


@admin.register(Escrow)
class EscrowAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'order_link', 'status', 'amount', 'commission_rate_pct',
        'commission_amount', 'net_payout', 'seller_destination',
        'funded_at', 'released_at',
    )
    list_filter = ('status', 'currency')
    search_fields = ('order__id', 'order__seller__username', 'payout_reference')
    readonly_fields = (
        'order', 'amount', 'currency', 'status',
        'gross_amount', 'commission_rate', 'commission_amount', 'payout_amount',
        'payout_reference', 'funded_at', 'seller_fulfilled_at',
        'release_requested_at', 'released_at', 'refunded_at', 'updated_at',
        'seller_destination_masked',
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'order__seller__shop', 'order__buyer'
        )

    def order_link(self, obj):
        return format_html('<a href="/orders/{}/">Order #{}</a>', obj.order_id, obj.order_id)
    order_link.short_description = 'Order'

    def commission_rate_pct(self, obj):
        if obj.commission_rate is None:
            return '-'
        return f'{float(obj.commission_rate) * 100:.2f}%'
    commission_rate_pct.short_description = 'Rate'

    def net_payout(self, obj):
        if obj.payout_amount is None:
            return '-'
        return f'KSh {obj.payout_amount:,.2f}'
    net_payout.short_description = 'Net Payout'

    def seller_destination(self, obj):
        return _masked_destination(obj)
    seller_destination.short_description = 'Payout Dest.'

    def seller_destination_masked(self, obj):
        return _masked_destination(obj)
    seller_destination_masked.short_description = 'Payout Destination (masked)'

    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False


@admin.register(EscrowTransaction)
class EscrowTransactionAdmin(admin.ModelAdmin):
    list_display  = ('id', 'escrow', 'event_type', 'created_at')
    list_filter   = ('event_type',)
    readonly_fields = ('escrow', 'event_type', 'payload', 'created_at')
    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False