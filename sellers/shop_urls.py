"""
Public shop URLs — mounted at /shops/ in JUKA/urls.py.
These are the clean, public-facing shop pages.
"""
from django.urls import path
from . import views

urlpatterns = [
    # /shops/<slug>/  — public shop page
    path('<slug:shop_slug>/', views.public_shop, name='public_shop'),
]
