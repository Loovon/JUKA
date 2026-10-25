import logging
import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .base import PaymentGateway


class PaymentGatewayError(Exception):
    pass


logger = logging.getLogger(__name__)


class PesaPalGateway(PaymentGateway):
    """PesaPal API 3.0 adapter for Kenya sandbox checkout flow."""

    def __init__(self):
        self.consumer_key = getattr(settings, 'PESAPAL_CONSUMER_KEY', '').strip()
        self.consumer_secret = getattr(settings, 'PESAPAL_CONSUMER_SECRET', '').strip()
        self.base_url = getattr(settings, 'PESAPAL_API_BASE_URL', 'https://cybqa.pesapal.com/pesapalv3').rstrip('/')
        self.ipn_id = getattr(settings, 'PESAPAL_IPN_ID', '').strip()
        if not self.consumer_key or not self.consumer_secret:
            raise ImproperlyConfigured('PESAPAL_CONSUMER_KEY and PESAPAL_CONSUMER_SECRET must be configured.')

    def _request(self, method, path, *, headers=None, json=None, params=None, diagnose_response=False):
        url = f'{self.base_url}{path}'
        request_headers = {'Content-Type': 'application/json'}
        if headers:
            request_headers.update(headers)
        try:
            response = requests.request(method, url, headers=request_headers, json=json, params=params, timeout=20)
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            if diagnose_response:
                self._log_registration_response(response, payload)
            response.raise_for_status()
        except (requests.RequestException, ValueError) as exc:
            raise PaymentGatewayError('PesaPal request failed.') from exc

        if isinstance(payload, dict) and payload.get('status') in {'error', 'failed', 'ERROR'}:
            raise PaymentGatewayError(payload.get('message', 'PesaPal rejected the request.'))
        return payload

    @staticmethod
    def _log_registration_response(response, payload):
        fields = sorted(str(key) for key in payload) if isinstance(payload, dict) else []
        error = payload.get('error') if isinstance(payload, dict) else None
        error_code = error.get('code') if isinstance(error, dict) else None
        error_message = error.get('message') if isinstance(error, dict) else None
        if isinstance(payload, dict):
            error_code = error_code or payload.get('error_code')
            error_message = error_message or payload.get('message')
            ipn_id = next((
                payload.get(key)
                for key in ('ipn_id', 'id', 'notification_id', 'ipnId')
                if payload.get(key) is not None
            ), None)
        else:
            ipn_id = None
        valid_ipn_id = (
            isinstance(ipn_id, (str, int))
            and not isinstance(ipn_id, bool)
            and bool(str(ipn_id).strip())
        )
        success_indicator = 'missing'
        if error:
            success_indicator = 'failure'
        elif isinstance(payload, dict) and isinstance(payload.get('success'), bool):
            success_indicator = 'success' if payload['success'] else 'failure'
        elif isinstance(payload, dict) and payload.get('status') is not None:
            status = str(payload['status']).strip().lower()
            if status in {'200', 'ok', 'success', 'successful', 'true'}:
                success_indicator = 'success'
            elif status in {'400', '401', '403', '404', '500', 'error', 'failed', 'failure', 'false'}:
                success_indicator = 'failure'
            else:
                success_indicator = 'unrecognized'

        logger.info(
            'PesaPal IPN registration response: http_status=%s content_type=%s '
            'top_level_fields=%s provider_success_indicator=%s error_code_present=%s '
            'error_message_present=%s ipn_id_present=%s',
            response.status_code,
            getattr(response, 'headers', {}).get('Content-Type', ''),
            fields,
            success_indicator,
            bool(error_code),
            bool(error_message),
            valid_ipn_id,
        )

    def _get_token(self):
        payload = self._request(
            'POST',
            '/api/Auth/RequestToken',
            json={
                'consumer_key': self.consumer_key,
                'consumer_secret': self.consumer_secret,
            },
        )
        token = payload.get('token') or payload.get('access_token')
        if not token:
            raise PaymentGatewayError('PesaPal did not return an access token.')
        return token

    def register_ipn_url(self, ipn_url):
        if not ipn_url:
            raise ImproperlyConfigured('A valid JUKA PesaPal IPN callback URL is required.')
        response = self._request(
            'POST',
            '/api/URLSetup/RegisterIPN',
            headers={'Authorization': f'Bearer {self._get_token()}'},
            json={
                'url': ipn_url,
                'ipn_notification_type': 'GET',
            },
            diagnose_response=True,
        )
        ipn_id = response.get('ipn_id') or response.get('id') or response.get('notification_id') or response.get('ipnId')
        if not ipn_id:
            raise PaymentGatewayError('PesaPal did not return an IPN ID.')
        return ipn_id

    def initialize_payment(self, payment, redirect_url):
        if not self.ipn_id:
            raise ImproperlyConfigured('PESAPAL_IPN_ID must be configured before submitting a PesaPal order.')
        if not redirect_url or not redirect_url.startswith('https://'):
            raise ImproperlyConfigured('PesaPal requires a publicly reachable HTTPS callback URL.')
        token = self._get_token()

        billing_address = {
            'first_name': payment.user.first_name or payment.user.username or 'Customer',
            'last_name': payment.user.last_name or 'Customer',
            'email_address': payment.user.email or f'{payment.user.username}@example.com',
            'phone_number': '',
            'country_code': 'KE',
            'city': '',
            'line_1': '',
            'line_2': '',
            'postal_code': '',
        }
        payload = {
            'id': str(payment.provider_reference),
            'currency': 'KES',
            'amount': str(payment.amount),
            'description': f'JUKA order {payment.order_id}',
            'callback_url': redirect_url,
            'notification_id': self.ipn_id,
            'billing_address': billing_address,
            'country_code': 'KE',
        }
        response = self._request(
            'POST',
            '/api/Transactions/SubmitOrderRequest',
            headers={'Authorization': f'Bearer {token}'},
            json=payload,
        )
        # PesaPal's production API returns "status": "200" (the HTTP code as a
        # string) on success. Accept null, recognised success words, and 2xx
        # HTTP-code strings.  Reject anything else (genuine API error responses).
        _raw_status = response.get('status') if isinstance(response, dict) else None
        _status_str = str(_raw_status).strip() if _raw_status is not None else ''
        _ACCEPTED = {'success', 'SUCCESS', 'ok', 'OK', '200', '201', ''}
        if isinstance(response, dict) and _status_str not in _ACCEPTED:
            raise PaymentGatewayError(response.get('message', 'PesaPal rejected the order submission.'))

        # Normalise redirect_url key (PesaPal sometimes uses redirectUrl).
        redirect_url_value = response.get('redirect_url') or response.get('redirectUrl')

        # Require a non-empty, absolute HTTPS redirect URL before declaring success.
        if not redirect_url_value or not str(redirect_url_value).startswith('https://'):
            raise PaymentGatewayError(
                'PesaPal did not return a valid HTTPS checkout URL.'
            )

        response['redirect_url'] = redirect_url_value
        return response

    def verify_transaction(self, transaction_id):
        if not transaction_id:
            raise PaymentGatewayError('PesaPal transaction tracking ID is required.')
        token = self._get_token()
        payload = self._request(
            'GET',
            '/api/Transactions/GetTransactionStatus',
            headers={'Authorization': f'Bearer {token}'},
            params={'orderTrackingId': transaction_id},
        )
        status_code = payload.get('status_code')
        if status_code is None:
            status_code = payload.get('status')
        try:
            status_code = int(status_code)
        except (TypeError, ValueError):
            status_code = str(status_code or '').strip().lower()

        status_map = {0: 'invalid', 1: 'completed', 2: 'failed', 3: 'reversed'}
        if isinstance(status_code, str):
            normalized_status = status_code.lower()
            if normalized_status == 'completed':
                status_value = 'completed'
            elif normalized_status in {'failed', 'failure'}:
                status_value = 'failed'
            elif normalized_status == 'invalid':
                status_value = 'invalid'
            elif normalized_status == 'reversed':
                status_value = 'reversed'
            else:
                status_value = normalized_status
        else:
            status_value = status_map.get(status_code, str(status_code).lower())

        normalized = {
            'status': status_value,
            'merchant_reference': (
                payload.get('merchant_reference')
                or payload.get('merchantRef')
                or payload.get('OrderMerchantReference')
                or payload.get('reference')
                or payload.get('merchant_ref')
            ),
            'amount': payload.get('amount'),
            'currency': payload.get('currency') or 'KES',
            'order_tracking_id': payload.get('order_tracking_id') or payload.get('OrderTrackingId') or transaction_id,
        }
        if normalized['status'] != 'completed':
            raise PaymentGatewayError(payload.get('message', 'PesaPal reported an unsuccessful payment.'))
        return normalized
