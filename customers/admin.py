from django.contrib import admin
from .models import CustomerProfile, CartItem, SavedItem, Review, AdvertLike, ProductView, MarketingSubscription


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'phone', 'loyalty_points')
    search_fields = ('user__username', 'user__email')


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ('user', 'advert', 'quantity', 'added_at')
    search_fields = ('user__username', 'advert__title')
    list_filter = ('added_at',)


@admin.register(SavedItem)
class SavedItemAdmin(admin.ModelAdmin):
    list_display = ('user', 'advert', 'saved_at')
    search_fields = ('user__username', 'advert__title')
    list_filter = ('saved_at',)


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('user', 'advert', 'rating', 'created_at')
    search_fields = ('user__username', 'advert__title')
    list_filter = ('rating', 'created_at')
    readonly_fields = ('created_at',)


@admin.register(AdvertLike)
class AdvertLikeAdmin(admin.ModelAdmin):
    list_display = ('user', 'advert', 'created_at')
    search_fields = ('user__username', 'advert__title')
    list_filter = ('created_at',)


@admin.register(ProductView)
class ProductViewAdmin(admin.ModelAdmin):
    list_display = ('user', 'advert', 'viewed_at')
    list_filter = ('viewed_at',)
    readonly_fields = ('viewed_at',)


@admin.register(MarketingSubscription)
class MarketingSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("email", "is_confirmed", "is_active", "consent_source", "consent_at", "confirmed_at")
    list_filter = ("is_confirmed", "is_active", "consent_source", "consent_at")
    search_fields = ("email", "user__username", "user__email")
    readonly_fields = ("consent_at", "confirmed_at", "unsubscribed_at", "created_at", "updated_at")
    actions = None
