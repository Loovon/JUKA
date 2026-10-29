from django.contrib import admin
from .models import (
    Advert, AdvertVariant, AdvertImage, Shop, SellerProfile, ShopImage,
    SellerVerification, VerificationDocument, ScamReport, AuditLog,
    SellerSubscription, SellerReview, PayoutAccountChange,
)

class AdvertVariantInline(admin.TabularInline):
    model = AdvertVariant
    extra = 1

class AdvertImageInline(admin.TabularInline):
    model = AdvertImage
    extra = 1

class AdvertAdmin(admin.ModelAdmin):
    inlines = [AdvertVariantInline, AdvertImageInline]
    list_display = ('title', 'seller', 'shop', 'price', 'active', 'created_at')
    search_fields = ('title', 'seller__username', 'shop__shop_name')
    list_filter = ('active', 'created_at')
    readonly_fields = ('created_at', 'slug')

admin.site.register(Advert, AdvertAdmin)
admin.site.register(SellerProfile)
admin.site.register(ShopImage)


class SellerVerificationAdmin(admin.ModelAdmin):
    list_display = ('seller', 'status', 'email_verified', 'phone_verified', 'id_verified', 'business_verified', 'updated_at')
    list_filter = ('status', 'updated_at')
    search_fields = ('seller__username', 'seller__email')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Seller', {'fields': ('seller',)}),
        ('Verification Status', {'fields': ('status',)}),
        ('Verification Checkboxes', {'fields': ('email_verified', 'phone_verified', 'id_verified', 'selfie_verified', 'business_verified')}),
        ('Timeline', {'fields': ('created_at', 'updated_at')}),
    )
    actions = ['mark_as_verified', 'mark_as_trusted']

    def mark_as_verified(self, request, queryset):
        queryset.update(status='verified')
    mark_as_verified.short_description = "Mark selected as Verified"

    def mark_as_trusted(self, request, queryset):
        queryset.update(status='trusted')
    mark_as_trusted.short_description = "Mark selected as Trusted"

admin.site.register(SellerVerification, SellerVerificationAdmin)


class VerificationDocumentAdmin(admin.ModelAdmin):
    list_display = ('seller', 'doc_type', 'status', 'uploaded_at', 'reviewed_by', 'reviewed_at')
    list_filter = ('doc_type', 'status', 'uploaded_at')
    search_fields = ('seller__username',)
    readonly_fields = ('uploaded_at', 'reviewed_at')
    fieldsets = (
        ('Document', {'fields': ('seller', 'doc_type', 'document')}),
        ('Review', {'fields': ('status', 'rejection_reason', 'reviewed_by', 'reviewed_at')}),
        ('Timeline', {'fields': ('uploaded_at',)}),
    )
    actions = ['approve_documents', 'reject_documents']

    def approve_documents(self, request, queryset):
        from django.utils import timezone
        queryset.update(status='approved', reviewed_by=request.user, reviewed_at=timezone.now())
    approve_documents.short_description = "Approve selected documents"

    def reject_documents(self, request, queryset):
        queryset.update(status='rejected')
    reject_documents.short_description = "Reject selected documents"

admin.site.register(VerificationDocument, VerificationDocumentAdmin)


class ScamReportAdmin(admin.ModelAdmin):
    list_display = ('reporter', 'report_type', 'subject', 'status', 'created_at', 'resolved_at')
    list_filter = ('report_type', 'status', 'created_at')
    search_fields = ('subject', 'reporter__username', 'reported_user__username')
    readonly_fields = ('created_at', 'resolved_at', 'reporter')
    fieldsets = (
        ('Report Details', {'fields': ('reporter', 'report_type', 'subject', 'description')}),
        ('Reported', {'fields': ('reported_user', 'reported_advert')}),
        ('Status & Resolution', {'fields': ('status', 'resolution_notes', 'created_at', 'resolved_at')}),
    )
    actions = ['mark_as_reviewing', 'mark_as_resolved']

    def mark_as_reviewing(self, request, queryset):
        queryset.update(status='reviewing')
    mark_as_reviewing.short_description = "Mark as Under Review"

    def mark_as_resolved(self, request, queryset):
        from django.utils import timezone
        queryset.update(status='resolved', resolved_at=timezone.now())
    mark_as_resolved.short_description = "Mark as Resolved"

admin.site.register(ScamReport, ScamReportAdmin)


class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('user', 'action', 'ip_address', 'timestamp')
    list_filter = ('action', 'timestamp')
    search_fields = ('user__username', 'ip_address', 'action')
    readonly_fields = ('user', 'action', 'description', 'ip_address', 'user_agent', 'timestamp')
    date_hierarchy = 'timestamp'

    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False

admin.site.register(AuditLog, AuditLogAdmin)


@admin.register(SellerSubscription)
class SellerSubscriptionAdmin(admin.ModelAdmin):
    list_display = ('seller', 'plan', 'is_active', 'amount_paid', 'expires_at')
    list_filter = ('plan', 'is_active')
    search_fields = ('seller__username',)


@admin.register(SellerReview)
class SellerReviewAdmin(admin.ModelAdmin):
    list_display = ('reviewer', 'seller', 'sentiment', 'created_at')
    list_filter = ('sentiment',)
    search_fields = ('reviewer__username', 'seller__username')


# ── Shop admin with payout audit IP/actor injection ───────────────────────────
@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        obj._changed_by = request.user
        xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
        obj._change_ip = xff.split(',')[-1].strip() if xff else request.META.get('REMOTE_ADDR', '')
        super().save_model(request, obj, form, change)


@admin.register(PayoutAccountChange)
class PayoutAccountChangeAdmin(admin.ModelAdmin):
    list_display = ('seller', 'field_name', 'masked_new_value', 'changed_by', 'ip_address', 'changed_at')
    list_filter = ('field_name', 'changed_at')
    search_fields = ('seller__shop_name', 'changed_by__username')
    readonly_fields = (
        'seller', 'changed_by', 'field_name', 'old_value_hmac',
        'new_value_hmac', 'masked_new_value', 'ip_address', 'changed_at',
    )
    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False