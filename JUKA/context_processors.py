from categories.models import Category
from django.conf import settings as dj_settings
from django.core.cache import cache

def categories_processor(request):
    # Expose whether Google OAuth credentials are configured so templates can
    # show or hide the Google sign-in button without calling provider_login_url
    # (which crashes when no SocialApp / APP config exists).
    _google_creds = bool(
        getattr(dj_settings, '_GOOGLE_CLIENT_ID', '').strip()
        and getattr(dj_settings, '_GOOGLE_CLIENT_SECRET', '').strip()
    )
    categories = cache.get('juka:global:categories:v1')
    if categories is None:
        categories = list(Category.objects.prefetch_related('children').order_by('parent_id', 'name'))
        cache.set('juka:global:categories:v1', categories, 300)
    return {
        "categories": categories,
        "GOOGLE_MAPS_API_KEY": dj_settings.GOOGLE_MAPS_API_KEY,
        "GOOGLE_ADS_CONVERSION_ID": dj_settings.GOOGLE_ADS_CONVERSION_ID,
        "GOOGLE_ADS_PAGE_VIEW_CONVERSION_LABEL": dj_settings.GOOGLE_ADS_PAGE_VIEW_CONVERSION_LABEL,
        "google_login_available": _google_creds,
    }

from customers.models import SavedItem, AdvertLike

def saved_items(request):
    saved_ids = set()
    liked_ids = set()
    if request.user.is_authenticated:
        saved_ids = set(SavedItem.objects.filter(user=request.user).values_list("advert_id", flat=True))
        liked_ids = set(AdvertLike.objects.filter(user=request.user).values_list("advert_id", flat=True))
    return {
        'user_saved_ids': saved_ids,
        'user_liked_ids': liked_ids,
    }

from messaging.models import Message, Notification
from orders.models import Order
from customers.models import Review
import logging as _logging
_ctx_logger = _logging.getLogger(__name__)

def unread_counts(request):
    if request.user.is_authenticated:
        cache_key = f"juka:unread:v2:{request.user.pk}:{request.session.get('last_feedback_check', '')}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            unread_messages = Message.objects.filter(receiver=request.user, is_read=False).count()
            unread_notifications = Notification.objects.filter(user=request.user, is_read=False).count()
            actionable_orders = (
                # Buyer: pending, unseen
                Order.objects.filter(
                    buyer=request.user, status='pending', buyer_seen_at__isnull=True,
                ).count()
                # Buyer: in-progress, seller fulfilled, unseen
                + Order.objects.filter(
                    buyer=request.user,
                    status='in_progress',
                    escrow__seller_fulfilled_at__isnull=False,
                    buyer_seen_at__isnull=True,
                ).count()
                # Seller: paid order waiting for acceptance, unseen
                + Order.objects.filter(
                    seller=request.user,
                    status__in=['accepted', 'in_progress'],
                    seller_seen_at__isnull=True,
                ).count()
            )
            # Unread feedback
            from sellers.models import Advert as SellerAdvert
            unread_feedback = 0
            if hasattr(request.user, 'sellerprofile'):
                from django.utils import timezone
                from datetime import timedelta
                seller_adverts = SellerAdvert.objects.filter(seller=request.user).values_list('id', flat=True)
                last_check = request.session.get('last_feedback_check')
                if last_check:
                    from django.utils.dateparse import parse_datetime
                    last_check_dt = parse_datetime(last_check)
                    if last_check_dt:
                        unread_feedback = Review.objects.filter(
                            advert_id__in=seller_adverts,
                            created_at__gt=last_check_dt,
                        ).count()
                else:
                    unread_feedback = Review.objects.filter(
                        advert_id__in=seller_adverts,
                        created_at__gte=timezone.now() - timedelta(days=7),
                    ).count()
        except Exception as exc:
            _ctx_logger.exception("unread_counts context processor failed: %s", exc)
            unread_messages = unread_notifications = actionable_orders = unread_feedback = 0
    else:
        unread_messages = 0
        unread_notifications = 0
        actionable_orders = 0
        unread_feedback = 0

    result = {
        'unread_messages': unread_messages,
        'unread_notifications': unread_notifications,
        'actionable_orders': actionable_orders,
        'unread_feedback': unread_feedback,
    }
    if request.user.is_authenticated:
        cache.set(cache_key, result, 20)
    return result