from django.urls import path
from . import views

urlpatterns = [
    path('email-preferences/', views.marketing_subscribe, name='marketing_subscribe'),
    path('email-preferences/confirm/<str:token>/', views.marketing_confirm, name='marketing_confirm'),
    path('email-preferences/unsubscribe/<str:token>/', views.marketing_unsubscribe, name='marketing_unsubscribe'),
    # Cart
    path('cart/', views.cart_detail, name='cart_detail'),
    path('cart/add/<int:advert_id>/', views.add_to_cart, name='add_to_cart'),
    path('cart/update/', views.update_cart, name='update_cart'),
    path('cart/remove/<int:item_id>/', views.remove_from_cart, name='remove_from_cart'),
    # Save / Like
    path('saved/', views.saved_items, name='saved_items'),
    path('save/<int:advert_id>/', views.save_item, name='save_item'),
    path('like/<int:advert_id>/', views.like_item, name='like_item'),
    # Reviews
    path('review/add/<int:advert_id>/', views.add_review, name='add_review'),
    # Reports
    path('report/', views.report_scam, name='report_scam'),
    # Seller trust reviews
    path('seller-review/<int:seller_id>/', views.review_seller, name='review_seller'),
    # Product view tracking (called via JS fetch)
    path('track-view/<int:advert_id>/', views.track_product_view, name='track_product_view'),
    # Subscription
    path('plans/', views.subscription_plans, name='subscription_plans'),
    path('subscribe/', views.activate_subscription, name='activate_subscription'),
]
