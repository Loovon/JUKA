from django.contrib import admin
from .models import Advert, AdvertVariant, AdvertImage

class AdvertVariantInline(admin.TabularInline):
    model = AdvertVariant
    extra = 1

class AdvertImageInline(admin.TabularInline):
    model = AdvertImage
    extra = 1

class AdvertAdmin(admin.ModelAdmin):
    inlines = [AdvertVariantInline, AdvertImageInline]
    list_display = ('title', 'seller', 'shop', 'price', 'active')
    search_fields = ('title', 'seller__username', 'shop__name')

admin.site.register(Advert, AdvertAdmin)