from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from sellers.models import Advert, Shop
from categories.models import Category


class StaticViewSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.5

    def items(self):
        return [
            "home",
            "hottest_deals",
            "how_to_sell",
            "privacy_policy",
            "terms",
        ]

    def location(self, item):
        return reverse(item)


class AdvertSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return Advert.objects.filter(active=True).select_related("shop", "seller").order_by("-updated_at", "-pk")

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return obj.get_absolute_url()


class ShopSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return Shop.objects.filter(active=True).order_by("-created_at", "-pk")

    def lastmod(self, obj):
        return obj.created_at

    def location(self, obj):
        return obj.get_absolute_url()


class CategorySitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.6

    def items(self):
        return Category.objects.all().order_by("name", "pk")

    def location(self, obj):
        return obj.get_absolute_url()
