from django.urls import path

from .views import flutterwave_webhook, pesapal_callback

urlpatterns = [
    path('webhooks/flutterwave/', flutterwave_webhook, name='flutterwave_webhook'),
    path('webhooks/pesapal/', pesapal_callback, name='pesapal_callback'),
]
