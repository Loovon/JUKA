"""
URL configuration for JUKA project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include, re_path
from django.contrib.auth import views as auth_views
from . import views
from .views import show_map
from django.conf.urls.static import static
from django.conf import settings
from django.views.static import serve
from django.contrib.sitemaps.views import sitemap
from django.views.generic import TemplateView
from .sitemaps import StaticViewSitemap, AdvertSitemap, ShopSitemap, CategorySitemap

sitemaps = {
    'static': StaticViewSitemap,
    'adverts': AdvertSitemap,
    'shops': ShopSitemap,
    'categories': CategorySitemap,
}

urlpatterns = [
    path('', views.home, name='home'),
    path('home/', views.home, name='home'),
    path('admin/', admin.site.urls),
    path('products/', include('products.urls')),
    path('accounts/', include('allauth.urls')),
    path('map/', show_map, name='map'),
    path("profile/", views.profile_page, name="profile"),
    path('seller/', include('sellers.urls')),
    path("notifications/", views.notifications, name="notifications"),
    path("search/", views.search_results, name="search"),
    path('customers/', include('customers.urls')),
    path("messages/", include("messaging.urls")),
    path("payments/", include("payments.urls")),
    path("privacy/", views.privacy_policy, name="privacy_policy"),
    path("terms/", views.terms, name="terms"),
    path("orders/", include("orders.urls")),
    path("deals/", views.hottest_deals, name="hottest_deals"),
    path("how-to-sell/", views.how_to_sell, name="how_to_sell"),
    # SEO
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),
    path('robots.txt', TemplateView.as_view(template_name='robots.txt', content_type='text/plain'), name='robots_txt'),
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