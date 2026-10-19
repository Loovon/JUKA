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
            "search",
            "map",
            "hottest_deals",
            "how_to_sell",
        ]

    def location(self, item):
        return reverse(item)


class AdvertSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return Advert.objects.filter(active=True)

    def lastmod(self, obj):
        return obj.created_at

    def location(self, obj):
        return obj.get_absolute_url()


class ShopSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return Shop.objects.filter(active=True)

    def lastmod(self, obj):
        return obj.created_at

    def location(self, obj):
        return obj.get_absolute_url()


class CategorySitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.6

    def items(self):
        return Category.objects.all()

    def location(self, obj):
        return obj.get_absolute_url()
