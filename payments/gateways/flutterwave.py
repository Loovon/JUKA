import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .base import PaymentGateway


class PaymentGatewayError(Exception):
    pass


class FlutterwaveGateway(PaymentGateway):
    def __init__(self):
        self.secret_key = getattr(settings, 'FLUTTERWAVE_SECRET_KEY', '').strip()
        self.base_url = getattr(settings, 'FLUTTERWAVE_API_BASE_URL', 'https://api.flutterwave.com/v3').rstrip('/')
        if not self.secret_key:
            raise ImproperlyConfigured('FLUTTERWAVE_SECRET_KEY must be configured.')

    def _request(self, method, path, **kwargs):
        try:
            response = requests.request(
                method,
                f'{self.base_url}{path}',
                headers={'Authorization': f'Bearer {self.secret_key}'},
                timeout=15,
                **kwargs,
            )
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise PaymentGatewayError('Flutterwave request failed.') from exc
        if payload.get('status') != 'success':
            raise PaymentGatewayError(payload.get('message', 'Flutterwave rejected the request.'))
        return payload.get('data', {})

    def initialize_payment(self, payment, redirect_url):
        return self._request(
            'POST',
            '/payments',
            json={
                'tx_ref': str(payment.provider_reference),
                'amount': str(payment.amount),
                'currency': payment.currency,
                'redirect_url': redirect_url,
                'customer': {
                    'email': payment.user.email,
                    'name': payment.user.get_full_name() or payment.user.username,
                },
                'customizations': {'title': 'JUKA'},
            },
        )

    def verify_transaction(self, transaction_id):
        return self._request('GET', f'/transactions/{transaction_id}/verify')
