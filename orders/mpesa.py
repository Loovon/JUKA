"""
M-Pesa Daraja API integration for JUKA escrow payments.
Uses STK Push (Lipa na M-Pesa Online) to initiate payment from buyer.

Environment variables required:
  MPESA_CONSUMER_KEY
  MPESA_CONSUMER_SECRET
  MPESA_SHORTCODE         (Paybill/Till number)
  MPESA_PASSKEY           (from Daraja dashboard)
  MPESA_CALLBACK_URL      (your public URL + /orders/mpesa/callback/)
  MPESA_ENVIRONMENT       (sandbox or production)
"""
import base64
import json
import logging
import os
from datetime import datetime

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

MPESA_ENV = os.environ.get('MPESA_ENVIRONMENT', 'sandbox')
BASE_URL = (
    'https://sandbox.safaricom.co.ke'
    if MPESA_ENV == 'sandbox'
    else 'https://api.safaricom.co.ke'
)


def _get_token():
    """Obtain OAuth access token from Daraja."""
    key = os.environ.get('MPESA_CONSUMER_KEY', '')
    secret = os.environ.get('MPESA_CONSUMER_SECRET', '')
    if not key or not secret:
        return None
    credentials = base64.b64encode(f'{key}:{secret}'.encode()).decode()
    try:
        resp = requests.get(
            f'{BASE_URL}/oauth/v1/generate?grant_type=client_credentials',
            headers={'Authorization': f'Basic {credentials}'},
            timeout=10,
        )
        resp.raise_for_status()
        return resp.json().get('access_token')
    except Exception as e:
        logger.error(f'M-Pesa token error: {e}')
        return None


def stk_push(phone_number: str, amount: int, account_reference: str, description: str) -> dict:
    """
    Initiate STK Push payment.

    Args:
        phone_number: Buyer phone in format 2547XXXXXXXX
        amount: Amount in KSh (integer)
        account_reference: Order ID or reference string
        description: Short description shown on phone

    Returns:
        dict with 'success', 'checkout_request_id', 'message'
    """
    token = _get_token()
    if not token:
        return {'success': False, 'message': 'M-Pesa not configured. Please pay manually.'}

    shortcode = os.environ.get('MPESA_SHORTCODE', '174379')
    passkey = os.environ.get('MPESA_PASSKEY', '')
    callback_url = os.environ.get('MPESA_CALLBACK_URL', 'https://juka.co.ke/orders/mpesa/callback/')

    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    password = base64.b64encode(
        f'{shortcode}{passkey}{timestamp}'.encode()
    ).decode()

    payload = {
        'BusinessShortCode': shortcode,
        'Password': password,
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
        resp = requests.post(
            f'{BASE_URL}/mpesa/stkpush/v1/processrequest',
            json=payload,
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
            },
            timeout=15,
        )
        data = resp.json()
        if data.get('ResponseCode') == '0':
            return {
                'success': True,
                'checkout_request_id': data.get('CheckoutRequestID'),
                'message': 'STK Push sent. Check your phone to complete payment.',
            }
        return {'success': False, 'message': data.get('errorMessage', 'STK Push failed.')}
    except Exception as e:
        logger.error(f'M-Pesa STK Push error: {e}')
        return {'success': False, 'message': 'Payment service unavailable. Try again.'}


def verify_stk_push(checkout_request_id: str) -> dict:
    """Query the status of an STK Push transaction."""
    token = _get_token()
    if not token:
        return {'success': False, 'message': 'Not configured'}

    shortcode = os.environ.get('MPESA_SHORTCODE', '174379')
    passkey = os.environ.get('MPESA_PASSKEY', '')
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    password = base64.b64encode(f'{shortcode}{passkey}{timestamp}'.encode()).decode()

    try:
        resp = requests.post(
            f'{BASE_URL}/mpesa/stkpushquery/v1/query',
            json={
                'BusinessShortCode': shortcode,
                'Password': password,
                'Timestamp': timestamp,
                'CheckoutRequestID': checkout_request_id,
            },
            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
            timeout=10,
        )
        data = resp.json()
        result_code = data.get('ResultCode')
        if result_code == '0':
            return {'success': True, 'paid': True, 'message': 'Payment confirmed'}
        elif result_code == '1032':
            return {'success': True, 'paid': False, 'message': 'Payment cancelled by user'}
        return {'success': True, 'paid': False, 'message': data.get('ResultDesc', 'Pending')}
    except Exception as e:
        logger.error(f'STK query error: {e}')
        return {'success': False, 'message': 'Query failed'}
