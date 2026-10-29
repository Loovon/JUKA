"""
JUKA escrow commission engine.

Rate source: seller's active SellerSubscription (plan-based per Terms §4).
Fallback: Hustler rate (8%) when no active subscription exists.
Never blocks payout -- uses fallback silently.

Rates per Terms:
  hustler  -> 8%   (Decimal('0.08'))
  verified -> 5%   (Decimal('0.05'))
  pro      -> 2.5% (Decimal('0.025'))
"""
import logging
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ObjectDoesNotExist

logger = logging.getLogger(__name__)

COMMISSION_RATES = {
    'hustler':  Decimal('0.08'),
    'verified': Decimal('0.05'),
    'pro':      Decimal('0.025'),
}
_DEFAULT_RATE = Decimal('0.08')  # Hustler fallback per Terms and CONFIRM-1


def get_commission_rate(seller):
    """
    Return the commission rate for a seller based on their active SellerSubscription.
    Falls back to Hustler rate (8%) if no active subscription exists.
    Never raises -- catch only ObjectDoesNotExist; log anything else at ERROR.
    """
    try:
        sub = seller.subscription  # OneToOne on AUTH_USER_MODEL
        if sub.is_active:
            return COMMISSION_RATES.get(sub.plan, _DEFAULT_RATE)
        return _DEFAULT_RATE
    except ObjectDoesNotExist:
        return _DEFAULT_RATE
    except Exception:
        logger.error(
            'Unexpected error looking up commission rate for seller %s; using default',
            getattr(seller, 'pk', '?'),
            exc_info=True,
        )
        return _DEFAULT_RATE


def calculate_commission(amount, rate):
    """
    Return the platform commission for amount at rate.
    Raises ValueError for negative amount or rate outside [0, 1].
    Result rounded to 2 d.p. with ROUND_HALF_UP.
    """
    if amount < Decimal('0'):
        raise ValueError(f'Commission amount must be non-negative; got {amount!r}')
    if rate < Decimal('0') or rate > Decimal('1'):
        raise ValueError(f'Commission rate must be between 0 and 1 inclusive; got {rate!r}')
    return (amount * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def calculate_seller_net(amount, rate):
    """Return seller net = amount - commission. Invariant: net + commission == amount."""
    return amount - calculate_commission(amount, rate)
