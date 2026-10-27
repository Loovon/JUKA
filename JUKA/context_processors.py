from categories.models import Category
from django.conf import settings as dj_settings

def categories_processor(request):
    # Expose whether Google OAuth credentials are configured so templates can
    # show or hide the Google sign-in button without calling provider_login_url
    # (which crashes when no SocialApp / APP config exists).
    _google_creds = bool(
        getattr(dj_settings, '_GOOGLE_CLIENT_ID', '').strip()
        and getattr(dj_settings, '_GOOGLE_CLIENT_SECRET', '').strip()
    )
    return {
        "categories": Category.objects.prefetch_related('children').all(),
        "GOOGLE_MAPS_API_KEY": dj_settings.GOOGLE_MAPS_API_KEY,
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

def unread_counts(request):
    if request.user.is_authenticated:
        unread_messages = Message.objects.filter(receiver=request.user, is_read=False).count()
        unread_notifications = Notification.objects.filter(user=request.user, is_read=False).count()
        actionable_orders = (
            # Buyer: paid order awaiting seller acceptance (pending + funds held)
            # — show until buyer has seen it
            Order.objects.filter(
                buyer=request.user, status='pending', buyer_seen_at__isnull=True,
            ).count()
            # Buyer: seller has fulfilled — needs buyer confirmation
            + Order.objects.filter(
                buyer=request.user,
                status='in_progress',
                escrow__seller_fulfilled_at__isnull=False,
                buyer_seen_at__isnull=True,
            ).count()
            # Seller: new paid order waiting for acceptance
            + Order.objects.filter(
                seller=request.user,
                status__in=['accepted', 'in_progress'],
                seller_seen_at__isnull=True,
            ).count()
        )
        # Unread feedback: reviews on seller's adverts that were created after the seller
        # last visited the feedback page. We use a simple proxy: reviews in the last 7 days
        # that belong to this seller's adverts and haven't triggered a notification yet.
        from sellers.models import Advert as SellerAdvert
        unread_feedback = 0
        if hasattr(request.user, 'sellerprofile'):
            from django.utils import timezone
            from datetime import timedelta
            seller_adverts = SellerAdvert.objects.filter(seller=request.user).values_list('id', flat=True)
            # Use the last_feedback_check stored in session as a lightweight "read" marker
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
                # First visit — count reviews from last 7 days
                unread_feedback = Review.objects.filter(
                    advert_id__in=seller_adverts,
                    created_at__gte=timezone.now() - timedelta(days=7),
                ).count()
    else:
        unread_messages = 0
        unread_notifications = 0
        actionable_orders = 0
        unread_feedback = 0

    return {
        'unread_messages': unread_messages,
        'unread_notifications': unread_notifications,
        'actionable_orders': actionable_orders,
        'unread_feedback': unread_feedback,
    }