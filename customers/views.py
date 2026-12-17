from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.contrib import messages as django_messages
from django.views.decorators.http import require_POST, require_GET
from JUKA.email import send_mail
from django.conf import settings

from .models import CartItem, SavedItem, CustomerProfile, Review, AdvertLike, ProductView
from sellers.models import Advert
from .forms import ReviewForm


# ─── CSRF helper ─────────────────────────────────────────────────────────────
def _is_ajax(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


def _login_required_ajax(view_func):
    """Like @login_required but returns JSON 401 for AJAX requests."""
    from functools import wraps
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            if _is_ajax(request):
                return JsonResponse({'success': False, 'error': 'login_required'}, status=401)
            from django.contrib.auth.views import redirect_to_login
            return redirect_to_login(request.get_full_path())
        return view_func(request, *args, **kwargs)
    return wrapper


# ─── Cart ─────────────────────────────────────────────────────────────────────

@login_required
def add_to_cart(request, advert_id):
    advert = get_object_or_404(Advert, id=advert_id)
    cart_item, created = CartItem.objects.get_or_create(user=request.user, advert=advert)
    if not created:
        cart_item.quantity += 1
        cart_item.save()
    return redirect('cart_detail')


@login_required
def cart_detail(request):
    cart_items = CartItem.objects.filter(user=request.user).select_related('advert', 'advert__shop', 'advert__seller').prefetch_related('advert__images')
    for item in cart_items:
        item.subtotal = item.advert.price * item.quantity
    total = sum(item.subtotal for item in cart_items)
    return render(request, "cart_detail.html", {"cart_items": cart_items, "total": total})


@login_required
def remove_from_cart(request, item_id):
    cart_item = get_object_or_404(CartItem, id=item_id, user=request.user)
    cart_item.delete()
    return redirect('cart_detail')


@login_required
def update_cart(request):
    if request.method == "POST":
        for key in request.POST:
            if key.startswith("quantity_"):
                item_id = key.split("_")[1]
                try:
                    cart_item = CartItem.objects.get(id=item_id, user=request.user)
                    if "increase" in request.POST and request.POST["increase"] == item_id:
                        cart_item.quantity += 1
                    elif "decrease" in request.POST and request.POST["decrease"] == item_id:
                        if cart_item.quantity > 1:
                            cart_item.quantity -= 1
                    cart_item.save()
                except CartItem.DoesNotExist:
                    pass
    return redirect("cart_detail")


# ─── Save ──────────────────────────────────────────────────────────────────────

@_login_required_ajax
def save_item(request, advert_id):
    advert = get_object_or_404(Advert, id=advert_id)
    saved_obj, created = SavedItem.objects.get_or_create(user=request.user, advert=advert)

    if not created:
        saved_obj.delete()
        is_saved = False
    else:
        is_saved = True

    save_count = SavedItem.objects.filter(advert=advert).count()

    if _is_ajax(request):
        return JsonResponse({'success': True, 'saved': is_saved, 'save_count': save_count})

    return redirect(request.META.get('HTTP_REFERER', '/'))


# ─── Like ──────────────────────────────────────────────────────────────────────

@_login_required_ajax
def like_item(request, advert_id):
    advert = get_object_or_404(Advert, id=advert_id)
    liked_obj, created = AdvertLike.objects.get_or_create(user=request.user, advert=advert)

    if not created:
        liked_obj.delete()
        is_liked = False
    else:
        is_liked = True

    like_count = AdvertLike.objects.filter(advert=advert).count()

    if _is_ajax(request):
        return JsonResponse({'success': True, 'liked': is_liked, 'like_count': like_count})

    return redirect(request.META.get('HTTP_REFERER', '/'))


# ─── Saved items list ──────────────────────────────────────────────────────────

@login_required
def saved_items(request):
    items = SavedItem.objects.filter(user=request.user).select_related('advert', 'advert__shop', 'advert__seller').prefetch_related('advert__images')
    return render(request, "saved_items.html", {"items": items})


# ─── Reviews ──────────────────────────────────────────────────────────────────

@login_required
def add_review(request, advert_id):
    advert = get_object_or_404(Advert, id=advert_id)
    if request.method == "POST":
        form = ReviewForm(request.POST, request.FILES)
        if form.is_valid():
            review = form.save(commit=False)
            review.advert = advert
            review.user = request.user
            review.save()
            django_messages.success(request, "Review submitted.")
            return redirect("product_detail", advert_id=advert.id)
    else:
        form = ReviewForm()
    return render(request, "reviews/add_review.html", {"form": form, "advert": advert})


# ─── Report scam / seller ──────────────────────────────────────────────────────

def report_scam(request):
    if request.method == 'POST':
        from sellers.models import ScamReport
        report_type = request.POST.get('type', 'listing')
        subject = request.POST.get('subject', '').strip()
        description = request.POST.get('description', '').strip()
        reported_user_id = request.POST.get('reported_user_id') or None
        reported_advert_id = request.POST.get('reported_advert_id') or None

        if not subject or not description:
            if _is_ajax(request):
                return JsonResponse({'success': False, 'message': 'All fields are required.'}, status=400)
            django_messages.error(request, 'Please fill in all fields.')
            return redirect(request.META.get('HTTP_REFERER', '/'))

        try:
            reporter = request.user if request.user.is_authenticated else None
            report = ScamReport.objects.create(
                reporter=reporter,
                report_type=report_type,
                subject=subject,
                description=description,
                reported_user_id=reported_user_id,
                reported_advert_id=reported_advert_id,
            )
            if _is_ajax(request):
                return JsonResponse({'success': True, 'message': 'Report submitted. We will review it shortly.', 'report_id': report.id})
            django_messages.success(request, 'Report submitted. We will review it shortly.')
        except Exception:
            if _is_ajax(request):
                return JsonResponse({'success': False, 'message': 'Could not submit report.'}, status=500)
            django_messages.error(request, 'Could not submit report.')
        return redirect(request.META.get('HTTP_REFERER', '/'))

    return render(request, 'report_scam.html', {})


# ─── Seller review (trust/distrust) ───────────────────────────────────────────

@login_required
def review_seller(request, seller_id):
    """Allow buyers to leave positive/negative sentiment reviews on a seller."""
    from django.contrib.auth import get_user_model
    from sellers.models import SellerReview
    User = get_user_model()

    seller = get_object_or_404(User, id=seller_id)
    if seller == request.user:
        if _is_ajax(request):
            return JsonResponse({'success': False, 'message': 'You cannot review yourself.'}, status=400)
        django_messages.error(request, 'You cannot review yourself.')
        return redirect(request.META.get('HTTP_REFERER', '/'))

    if request.method == 'POST':
        sentiment = request.POST.get('sentiment', 'positive')
        comment = request.POST.get('comment', '').strip()
        if not comment:
            if _is_ajax(request):
                return JsonResponse({'success': False, 'message': 'Comment is required.'}, status=400)
            django_messages.error(request, 'Comment is required.')
            return redirect(request.META.get('HTTP_REFERER', '/'))

        SellerReview.objects.update_or_create(
            seller=seller, reviewer=request.user,
            defaults={'sentiment': sentiment, 'comment': comment}
        )
        if _is_ajax(request):
            pos = SellerReview.objects.filter(seller=seller, sentiment='positive').count()
            neg = SellerReview.objects.filter(seller=seller, sentiment='negative').count()
            return JsonResponse({'success': True, 'positive': pos, 'negative': neg})
        django_messages.success(request, 'Your feedback has been submitted.')
        return redirect(request.META.get('HTTP_REFERER', '/'))

    return redirect(request.META.get('HTTP_REFERER', '/'))


# ─── Product view tracking ──────────────────────────────────────────────────────

def track_product_view(request, advert_id):
    """Record a product page view for recommendations."""
    from JUKA.consent import analytics_consent_granted
    if not analytics_consent_granted(request):
        return JsonResponse({'ok': True, 'tracked': False})
    try:
        advert = Advert.objects.get(id=advert_id, active=True)
        user = request.user if request.user.is_authenticated else None
        session_key = request.session.session_key or ''
        if not session_key and not request.session.session_key:
            request.session.create()
            session_key = request.session.session_key or ''

        # Only record once per session/user per advert per hour to avoid spam
        from django.utils import timezone
        from datetime import timedelta
        one_hour_ago = timezone.now() - timedelta(hours=1)
        already = ProductView.objects.filter(
            advert=advert,
            viewed_at__gte=one_hour_ago
        )
        if user:
            already = already.filter(user=user)
        else:
            already = already.filter(session_key=session_key)

        if not already.exists():
            ProductView.objects.create(advert=advert, user=user, session_key=session_key)
    except Advert.DoesNotExist:
        pass
    return JsonResponse({'ok': True})


# ─── Subscription / payment ───────────────────────────────────────────────────

def subscription_plans(request):
    """Show membership plans and payment instructions."""
    from sellers.models import SellerSubscription
    current_sub = None
    if request.user.is_authenticated:
        try:
            current_sub = SellerSubscription.objects.get(seller=request.user)
        except SellerSubscription.DoesNotExist:
            pass
    return render(request, 'subscription_plans.html', {'current_sub': current_sub})


@login_required
@require_POST
def activate_subscription(request):
    """Manually activate a subscription after admin confirms payment."""
    from sellers.models import SellerSubscription, Shop
    from django.utils import timezone
    from datetime import timedelta

    plan = request.POST.get('plan', 'hustler')
    mpesa_ref = request.POST.get('mpesa_reference', '').strip()

    if plan not in ('hustler', 'verified', 'pro'):
        django_messages.error(request, 'Invalid plan.')
        return redirect('subscription_plans')

    amount_map = {'hustler': 500, 'verified': 2500, 'pro': 5000}

    sub, _ = SellerSubscription.objects.update_or_create(
        seller=request.user,
        defaults={
            'plan': plan,
            'is_active': False,  # admin must confirm payment first
            'mpesa_reference': mpesa_ref,
            'amount_paid': amount_map[plan],
            'started_at': timezone.now(),
            'expires_at': timezone.now() + timedelta(days=30),
        }
    )

    # Update shop rank to match plan
    try:
        shop = Shop.objects.get(seller=request.user)
        shop.rank = plan
        shop.save(update_fields=['rank'])
    except Shop.DoesNotExist:
        pass

    django_messages.success(
        request,
        f'Payment request submitted for {plan.title()} plan (KSh {amount_map[plan]}). '
        'Our team will activate your account within 24 hours after confirming your M-Pesa payment.'
    )

    # Send confirmation email
    try:
        send_mail(
            subject=f'JUKA Subscription Request – {plan.title()} Plan',
            message=(
                f'Hello {request.user.first_name or request.user.username},\n\n'
                f'We have received your subscription request for the {plan.title()} plan (KSh {amount_map[plan]}/month).\n'
                f'M-Pesa Reference: {mpesa_ref or "Not provided"}\n\n'
                'Our team will verify your payment and activate your account within 24 hours.\n\n'
                'Thank you for joining JUKA!\n'
                'The JUKA Team'
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[request.user.email],
            fail_silently=False,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Failed to send seller subscription confirmation to user_id=%s", request.user.pk)

    return redirect('my_adverts' if request.user.is_seller else 'setup_seller_profile')


# ─── Email marketing preferences (double opt-in) ─────────────────────────────
def marketing_subscribe(request):
    """Collect an explicit marketing opt-in; never subscribe users automatically."""
    from django.core import signing
    from django.utils import timezone
    from .models import MarketingSubscription

    if request.method != "POST":
        return render(request, "marketing_preferences.html")

    email = (request.POST.get("email") or "").strip().lower()
    if request.POST.get("marketing_consent") != "yes":
        django_messages.error(request, "Please confirm that you want to receive JUKA promotional emails.")
        return render(request, "marketing_preferences.html", {"email": email}, status=400)
    if not email or "@" not in email or len(email) > 254:
        django_messages.error(request, "Enter a valid email address.")
        return render(request, "marketing_preferences.html", {"email": email}, status=400)

    subscription, _ = MarketingSubscription.objects.update_or_create(
        email=email,
        defaults={
            "user": request.user if request.user.is_authenticated else None,
            "is_confirmed": False,
            "is_active": False,
            "consent_source": "JUKA website signup form",
            "consent_at": timezone.now(),
            "confirmed_at": None,
            "unsubscribed_at": None,
        },
    )
    token = signing.TimestampSigner(salt="juka-marketing-confirm").sign(email)
    confirm_url = request.build_absolute_uri(
        reverse("marketing_confirm", kwargs={"token": token})
    )
    unsubscribe_token = signing.TimestampSigner(salt="juka-marketing-unsubscribe").sign(email)
    unsubscribe_url = request.build_absolute_uri(
        reverse("marketing_unsubscribe", kwargs={"token": unsubscribe_token})
    )
    try:
        send_mail(
            "Confirm your JUKA updates",
            (
                "Hello,\n\nPlease confirm that you want to receive JUKA product discoveries, "
                "marketplace news and promotional emails.\n\n"
                f"Confirm subscription: {confirm_url}\n\n"
                "If you did not request this, you can ignore this email.\n\nThe JUKA Team"
            ),
            settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False,
        )
    except Exception:
        django_messages.error(request, "We couldn't send the confirmation email. Please try again later.")
        return render(request, "marketing_preferences.html", {"email": email}, status=503)

    return render(request, "marketing_preferences.html", {"confirmation_sent": True, "email": email})


def marketing_confirm(request, token):
    from django.core import signing
    from django.utils import timezone
    from .models import MarketingSubscription
    try:
        email = signing.TimestampSigner(salt="juka-marketing-confirm").unsign(token, max_age=60 * 60 * 24 * 7)
        subscription = MarketingSubscription.objects.get(email=email, is_active=False, is_confirmed=False)
    except (signing.BadSignature, signing.SignatureExpired, MarketingSubscription.DoesNotExist):
        return render(request, "marketing_preferences.html", {"invalid_link": True}, status=400)
    subscription.is_confirmed = True
    subscription.is_active = True
    subscription.confirmed_at = timezone.now()
    subscription.save(update_fields=["is_confirmed", "is_active", "confirmed_at", "updated_at"])
    return render(request, "marketing_preferences.html", {"confirmed": True, "email": email})


def marketing_unsubscribe(request, token):
    from django.core import signing
    from django.utils import timezone
    from .models import MarketingSubscription
    try:
        email = signing.TimestampSigner(salt="juka-marketing-unsubscribe").unsign(token, max_age=60 * 60 * 24 * 365 * 2)
        subscription = MarketingSubscription.objects.get(email=email)
    except (signing.BadSignature, signing.SignatureExpired, MarketingSubscription.DoesNotExist):
        return render(request, "marketing_preferences.html", {"invalid_link": True}, status=400)
    if subscription.is_active:
        subscription.is_active = False
        subscription.unsubscribed_at = timezone.now()
        subscription.save(update_fields=["is_active", "unsubscribed_at", "updated_at"])
    return render(request, "marketing_preferences.html", {"unsubscribed": True, "email": email})
