from django.urls import path
from django.views.generic import RedirectView
from . import views

urlpatterns = [
    # ── Canonical URLs (included at /listings/ prefix) ────────────────────
    # /listings/             → product list
    path('', views.product_list, name='product_list'),

    # /listings/<slug>/      → product detail (slug-only, no ID)
    path('<slug:advert_slug>/', views.product_detail, name='product_detail_with_slug'),

    # /listings/category/<slug>/
    path('category/<slug:category_slug>/', views.product_list_by_category,
         name='product_list_by_category'),

    # Recommendations JSON endpoint (internal)
    path('recommendations/', views.get_recommendations, name='get_recommendations'),

    # ── 301 redirect handlers (also mounted under /products/ prefix) ──────
    # These have no name= so they never win URL reversal — only URL resolution.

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

    # /products/index/  →  /listings/
    path('index/', RedirectView.as_view(url='/listings/', permanent=True)),

    # ── Auth-gated action routes (never in the address bar) ───────────────
    path('save/<int:advert_id>/', views.save_advert, name='save_advert'),
    path('saved/', views.saved_list, name='saved_list'),
    path('offer/<int:offer_id>/', views.offer_detail, name='offer_detail'),
    path('review/edit/<int:review_id>/', views.edit_review, name='edit_review'),
    path('review/delete/<int:review_id>/', views.delete_review, name='delete_review'),
]
