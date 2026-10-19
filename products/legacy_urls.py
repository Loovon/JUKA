"""
Legacy redirect URLs — mounted at /products/ prefix.

These exist purely to 301-redirect old URLs to the new /listings/ canonical
versions. They have NO name= arguments so they never interfere with reverse().
"""
from django.urls import path
from django.views.generic import RedirectView
from . import views

urlpatterns = [
    # /products/products/<int>/<slug>/  →  /listings/<slug>/
    path('products/<int:advert_id>/<slug:advert_slug>/',
         views.redirect_old_advert_url),

    # /products/products/<int>/  →  /listings/<slug>/
    path('products/<int:advert_id>/',
         views.redirect_old_advert_id_url),

    # /products/products/category/<slug>/  →  /listings/category/<slug>/
    path('products/category/<slug:category_slug>/',
         views.redirect_old_category_url),

    # /products/products/  →  /listings/
    path('products/', RedirectView.as_view(url='/listings/', permanent=True)),

    # /products/  →  /listings/
    path('', RedirectView.as_view(url='/listings/', permanent=True)),

    # /products/index/ → /listings/
    path('index/', RedirectView.as_view(url='/listings/', permanent=True)),
]
