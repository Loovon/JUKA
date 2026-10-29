from django.urls import path
from . import views

urlpatterns = [
    path('', views.my_orders, name='my_orders'),
    path('create/<int:advert_id>/', views.create_order, name='create_order'),
    path('<int:order_id>/', views.order_detail, name='order_detail'),
    path('<int:order_id>/pay/', views.initiate_payment, name='initiate_payment'),
    path('<int:order_id>/accept/', views.accept_order, name='accept_order'),
    path('<int:order_id>/fulfill/', views.fulfill_order, name='fulfill_order'),
    path('<int:order_id>/evidence/', views.upload_evidence, name='upload_evidence'),
    path('<int:order_id>/complete/', views.complete_order, name='complete_order'),
    path('<int:order_id>/dispute/', views.raise_dispute, name='raise_dispute'),
    path('mpesa/callback/', views.mpesa_callback, name='mpesa_callback'),
    path('admin/disputes/', views.admin_disputes, name='admin_disputes'),
    path('admin/disputes/<int:dispute_id>/resolve/', views.resolve_dispute, name='resolve_dispute'),
    path('admin/escrow/<int:escrow_id>/staff-release/', views.staff_escrow_release, name='staff_escrow_release'),
]