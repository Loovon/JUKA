"""
URL configuration for JUKA project.
"""
from django.contrib import admin
from django.urls import path, include, re_path
from . import views
from .views import show_map
from django.conf.urls.static import static
from django.conf import settings
from django.views.static import serve
from django.contrib.sitemaps.views import sitemap
from django.views.generic import TemplateView, RedirectView
from .sitemaps import StaticViewSitemap, AdvertSitemap, ShopSitemap, CategorySitemap

sitemaps = {
    'static': StaticViewSitemap,
    'adverts': AdvertSitemap,
    'shops': ShopSitemap,
    'categories': CategorySitemap,
}

urlpatterns = [
    # ── Home ──────────────────────────────────────────────────────────────
    path('', views.home, name='home'),
    path('home/', RedirectView.as_view(url='/', permanent=True)),  # 301 old duplicate

    # ── Admin (unchanged) ─────────────────────────────────────────────────
    path('admin/', admin.site.urls),

    # ── Auth (allauth — DO NOT CHANGE) ────────────────────────────────────
    path('accounts/', include('allauth.urls')),

    # ── Public listings (adverts) — canonical /listings/ prefix ──────────
    path('listings/', include('products.urls')),
    path('categories/', __import__('categories.views', fromlist=['category_index']).category_index, name='category_index'),

    # ── Old /products/... patterns — 301 redirects, no competing URL names ──
    path('products/', include('products.legacy_urls')),

    # ── Public shop pages — /shops/<slug>/ ───────────────────────────────
    path('shops/', include('sellers.shop_urls')),

    # ── Seller dashboard (private, login-gated) ───────────────────────────
    path('seller/', include('sellers.urls')),

    # ── Other public pages ────────────────────────────────────────────────
    path('map/', show_map, name='map'),
    path('profile/', views.profile_page, name='profile'),
    path('search/', views.search_results, name='search'),
    path('privacy-policy/', views.privacy_policy, name='privacy_policy'),
    path('privacy/', RedirectView.as_view(pattern_name='privacy_policy', permanent=True)),  # legacy URL → canonical policy
    path('terms/', views.terms, name='terms'),
    path('deals/', views.hottest_deals, name='hottest_deals'),
    path('how-to-sell/', views.how_to_sell, name='how_to_sell'),

    # ── Root /notifications/ stub → real notifications (temporary redirect) ──
    path('notifications/', RedirectView.as_view(
        pattern_name='notifications', permanent=False)),

    # ── App URLs ──────────────────────────────────────────────────────────
    path('customers/', include('customers.urls')),
    path('messages/', include('messaging.urls')),
    path('payments/', include('payments.urls')),
    path('orders/', include('orders.urls')),

    # ── SEO ───────────────────────────────────────────────────────────────
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps},
         name='django.contrib.sitemaps.views.sitemap'),
    path('ads.txt',
         TemplateView.as_view(template_name='ads.txt', content_type='text/plain'),
         name='ads_txt'),
    path('robots.txt',
         TemplateView.as_view(template_name='robots.txt', content_type='text/plain'),
         name='robots_txt'),
    path('llms.txt',
         TemplateView.as_view(template_name='llms.txt', content_type='text/plain'),
         name='llms_txt'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
if not settings.DEBUG:
    urlpatterns += [
        re_path(
            r'^media/(?P<path>.*)$',
            serve,
            {'document_root': settings.MEDIA_ROOT},
        ),
    ]
