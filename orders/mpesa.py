"""M-Pesa Daraja STK Push integration for JUKA order payments."""
import base64
import logging
import re
from datetime import datetime, timedelta, timezone

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def _base_url():
    environment = getattr(settings, 'MPESA_ENVIRONMENT', 'sandbox').strip().lower()
    if environment == 'sandbox':
        return 'https://sandbox.safaricom.co.ke'
    if environment == 'production':
        return 'https://api.safaricom.co.ke'
    raise ValueError('MPESA_ENVIRONMENT must be sandbox or production.')


def _get_token():
    key = getattr(settings, 'MPESA_CONSUMER_KEY', '')
    secret = getattr(settings, 'MPESA_CONSUMER_SECRET', '')
    if not key or not secret:
        return None
    credentials = base64.b64encode(f'{key}:{secret}'.encode()).decode()
    try:
        response = requests.get(
            f'{_base_url()}/oauth/v1/generate?grant_type=client_credentials',
            headers={'Authorization': f'Basic {credentials}'},
            timeout=10,
        )
        response.raise_for_status()
        return response.json().get('access_token')
    except (requests.RequestException, ValueError) as exc:
        logger.error('M-Pesa token request failed: %s', type(exc).__name__)
        return None


def _timestamp():
    east_africa_time = timezone(timedelta(hours=3))
    return datetime.now(east_africa_time).strftime('%Y%m%d%H%M%S')


def _password(shortcode, passkey, timestamp):
    return base64.b64encode(f'{shortcode}{passkey}{timestamp}'.encode()).decode()


def stk_push(phone_number: str, amount: int, account_reference: str, description: str) -> dict:
    """Initiate an STK Push and return the provider checkout identifier."""
    phone_number = phone_number.strip().replace(' ', '').replace('+', '')
    if phone_number.startswith(('07', '01')):
        phone_number = '254' + phone_number[1:]
    elif phone_number.startswith(('7', '1')):
        phone_number = '254' + phone_number
    if not re.fullmatch(r'254[17]\d{8}', phone_number):
        return {'success': False, 'message': 'Enter a valid Kenyan M-Pesa phone number.'}
    if amount <= 0:
        return {'success': False, 'message': 'Payment amount must be greater than zero.'}

    callback_url = getattr(settings, 'MPESA_CALLBACK_URL', '').strip()
    if not callback_url.startswith('https://'):
        return {'success': False, 'message': 'Configure a public HTTPS M-Pesa callback URL.'}
    token = _get_token()
    if not token:
        return {'success': False, 'message': 'M-Pesa is not configured. Try another payment method.'}

    shortcode = getattr(settings, 'MPESA_SHORTCODE', '174379')
    timestamp = _timestamp()
    payload = {
        'BusinessShortCode': shortcode,
        'Password': _password(shortcode, getattr(settings, 'MPESA_PASSKEY', ''), timestamp),
        'Timestamp': timestamp,
        'TransactionType': 'CustomerPayBillOnline',
        'Amount': amount,
        'PartyA': phone_number,
        'PartyB': shortcode,
        'PhoneNumber': phone_number,
        'CallBackURL': callback_url,
        'AccountReference': account_reference[:12],
        'TransactionDesc': description[:20],
    }
    try:
        response = requests.post(
            f'{_base_url()}/mpesa/stkpush/v1/processrequest',
            json=payload,
            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
        if data.get('ResponseCode') == '0' and data.get('CheckoutRequestID'):
            return {
                'success': True,
                'checkout_request_id': data['CheckoutRequestID'],
                'message': 'STK Push sent. Check your phone to complete payment.',
            }
        return {'success': False, 'message': data.get('errorMessage', 'STK Push failed.')}
    except (requests.RequestException, ValueError) as exc:
        logger.error('M-Pesa STK Push failed: %s', type(exc).__name__)
        return {'success': False, 'message': 'Payment service unavailable. Try again.'}


def verify_stk_push(checkout_request_id: str) -> dict:
    """Query Daraja directly to confirm whether an STK Push was paid."""
    token = _get_token()
    if not token:
        return {'success': False, 'message': 'M-Pesa is not configured.'}

    shortcode = getattr(settings, 'MPESA_SHORTCODE', '174379')
    timestamp = _timestamp()
    payload = {
        'BusinessShortCode': shortcode,
        'Password': _password(shortcode, getattr(settings, 'MPESA_PASSKEY', ''), timestamp),
        'Timestamp': timestamp,
        'CheckoutRequestID': checkout_request_id,
    }
    try:
        response = requests.post(
            f'{_base_url()}/mpesa/stkpushquery/v1/query',
            json=payload,
            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        result_code = str(data.get('ResultCode', ''))
        return {
            'success': True,
            'paid': result_code == '0',
            'message': data.get('ResultDesc', 'Payment status received.'),
        }
    except (requests.RequestException, ValueError) as exc:
        logger.error('M-Pesa transaction query failed: %s', type(exc).__name__)
        return {'success': False, 'message': 'Unable to verify payment status.'}
