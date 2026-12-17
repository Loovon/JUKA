from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Avg
from django.http import JsonResponse, HttpResponsePermanentRedirect
from django.core.paginator import Paginator

from categories.models import Category
from sellers.models import Advert, AdvertVariant, ScamReport, SellerReview
from customers.models import SavedItem, Review, ProductView, AdvertLike
from customers.forms import ReviewForm
from products.models import Offer


def index(request):
    adverts = (Advert.objects.filter(active=True)
               .select_related('shop', 'seller')
               .prefetch_related('images')
               .annotate(saved_count=Count('saveditem', distinct=True), like_count=Count('likes', distinct=True))
               .order_by('-created_at')[:100])
    return render(request, "index.html", {
        "adverts": adverts,
        "categories": Category.objects.order_by('parent_id', 'name'),
        "show_sidebar": True,
    })


def product_list(request):
    adverts = (Advert.objects.filter(active=True)
               .select_related('shop', 'seller')
               .prefetch_related('images', 'saveditem_set', 'likes'))

    category_name = request.GET.get("category")
    if category_name:
        adverts = adverts.filter(subcategory__name=category_name)

    min_price = request.GET.get("min_price")
    max_price = request.GET.get("max_price")
    if min_price:
        adverts = adverts.filter(price__gte=min_price)
    if max_price:
        adverts = adverts.filter(price__lte=max_price)

    adverts = adverts.annotate(saved_count=Count('saveditem', distinct=True), like_count=Count('likes', distinct=True))
    paginator = Paginator(adverts.order_by('-created_at', '-pk'), 24)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    return render(request, "product_list.html", {
        "page_obj": page_obj,
        "adverts": page_obj.object_list,
        "categories": Category.objects.order_by('parent_id', 'name'),
        "show_sidebar": True,
    })


def get_recommendations(request):
    if not request.user.is_authenticated:
        popular = (Advert.objects.filter(active=True)
                   .annotate(save_count=Count('saveditem'))
                   .order_by('-save_count')[:6])
        return JsonResponse({'recommendations': [
            {'id': a.id, 'title': a.title, 'price': float(a.price), 'url': a.get_absolute_url(),
             'image': a.image.url if a.image else None}
            for a in popular
        ]})

    saved_ids = SavedItem.objects.filter(user=request.user).values_list('advert_id', flat=True)
    saved_cats = Advert.objects.filter(id__in=saved_ids).values_list('subcategory_id', flat=True).distinct()
    recs = (Advert.objects.filter(active=True, subcategory_id__in=saved_cats)
            .exclude(id__in=saved_ids)
            .annotate(save_count=Count('saveditem'))
            .order_by('-save_count')[:6])
    return JsonResponse({'recommendations': [
        {'id': a.id, 'title': a.title, 'price': float(a.price), 'url': a.get_absolute_url(),
         'image': a.image.url if a.image else None}
        for a in recs
    ]})


def product_list_by_category(request, category_slug):
    category = get_object_or_404(Category, slug=category_slug)

    if category.children.exists():
        base_qs = Advert.objects.filter(subcategory__in=category.children.all())
    else:
        base_qs = Advert.objects.filter(subcategory=category)

    q = request.GET
    adverts = base_qs.filter(active=True)

    if q.get("min_price"): adverts = adverts.filter(price__gte=q["min_price"])
    if q.get("max_price"): adverts = adverts.filter(price__lte=q["max_price"])
    if q.get("size"):       adverts = adverts.filter(size=q["size"])
    if q.get("color"):      adverts = adverts.filter(color=q["color"])
    if q.get("thickness"):  adverts = adverts.filter(thickness=q["thickness"])
    if q.get("type"):       adverts = adverts.filter(type=q["type"])
    if q.get("weight"):     adverts = adverts.filter(weight=q["weight"])
    if q.get("shape"):      adverts = adverts.filter(shape=q["shape"])

    def opts(field):
        return (base_qs.exclude(**{f"{field}__isnull": True}).exclude(**{field: ""})
                .values_list(field, flat=True).distinct().order_by(field))

    adverts = adverts.select_related('shop', 'seller').prefetch_related('images').annotate(
        saved_count=Count('saveditem', distinct=True),
        like_count=Count('likes', distinct=True),
    )
    paginator = Paginator(adverts, 24)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    return render(request, "product_list.html", {
        "category": category, "adverts": page_obj.object_list, "page_obj": page_obj,
        "categories": Category.objects.all(),
        "sizes": opts("size"), "colors": opts("color"), "thicknesses": opts("thickness"),
        "types": opts("type"), "weights": opts("weight"), "shapes": opts("shape"),
        "selected": {k: q.get(k, "") for k in ("min_price", "max_price", "size", "color", "thickness", "type", "weight", "shape")},
        "show_sidebar": True,
    })


def product_detail(request, advert_slug=None, advert_id=None):
    """
    Canonical view: looks up by slug.
    advert_id is kept as an optional kwarg only so old internal callers
    (redirect helpers below) can reuse this function signature cleanly.
    """
    if advert_slug:
        advert = get_object_or_404(
            Advert.objects.select_related('shop', 'seller', 'parent_category', 'subcategory')
                          .prefetch_related('reviews__user', 'variants__images', 'images',
                                            'saveditem_set', 'likes'),
            slug=advert_slug
        )
    else:
        # Fallback path used by redirect helpers — never reached by normal navigation
        advert = get_object_or_404(
            Advert.objects.select_related('shop', 'seller', 'parent_category', 'subcategory')
                          .prefetch_related('reviews__user', 'variants__images', 'images',
                                            'saveditem_set', 'likes'),
            id=advert_id
        )

    # Keep request identity available to the page even when analytics consent is absent.
    # Optional browsing analytics are recorded only after explicit consent.
    user = request.user if request.user.is_authenticated else None
    session_key = request.session.session_key or ''
    from JUKA.consent import analytics_consent_granted
    if analytics_consent_granted(request):
        from django.utils import timezone
        from datetime import timedelta
        if not session_key:
            request.session.create()
            session_key = request.session.session_key or ''
        one_hour_ago = timezone.now() - timedelta(hours=1)
        qs = ProductView.objects.filter(advert=advert, viewed_at__gte=one_hour_ago)
        qs = qs.filter(user=user) if user else qs.filter(session_key=session_key)
        if not qs.exists():
            ProductView.objects.create(advert=advert, user=user, session_key=session_key)

    # ── Seller trust data ─────────────────────────────────────────────────────
    seller = advert.seller
    seller_review_counts = SellerReview.objects.filter(seller=seller).aggregate(
        positive=Count('id', filter=Q(sentiment='positive')),
        negative=Count('id', filter=Q(sentiment='negative')),
    )
    seller_pos = seller_review_counts['positive'] or 0
    seller_neg = seller_review_counts['negative'] or 0
    seller_reports = ScamReport.objects.filter(reported_user=seller, status__in=['submitted', 'reviewing']).count()
    total_trust_reviews = seller_pos + seller_neg
    trust_score = round((seller_pos / total_trust_reviews) * 100) if total_trust_reviews > 0 else None

    # Has current user already reviewed this seller?
    user_seller_review = None
    if user:
        try:
            user_seller_review = SellerReview.objects.get(seller=seller, reviewer=user)
        except SellerReview.DoesNotExist:
            pass

    # ── Recently viewed (for this user/session) ───────────────────────────────
    recently_viewed_qs = ProductView.objects.filter(advert__active=True).exclude(advert=advert)
    if user:
        recently_viewed_qs = recently_viewed_qs.filter(user=user)
    else:
        recently_viewed_qs = recently_viewed_qs.filter(session_key=session_key)
    recently_viewed_ids = (recently_viewed_qs.order_by('-viewed_at')
                           .values_list('advert_id', flat=True).distinct()[:6])
    recently_viewed = (Advert.objects.filter(id__in=recently_viewed_ids, active=True)
                       .select_related('shop').prefetch_related('images'))

    # ── Similar products ──────────────────────────────────────────────────────
    similar = Advert.objects.none()
    if advert.subcategory:
        similar = (Advert.objects.filter(active=True, subcategory=advert.subcategory)
                   .select_related('shop').prefetch_related('images')
                   .exclude(id=advert.id)[:6])

    reviews = advert.reviews.select_related('user').all()
    avg_rating = reviews.aggregate(a=Avg('rating'))['a'] or 0

    return render(request, "product_detail.html", {
        "advert": advert,
        "reviews": reviews,
        "avg_rating": round(avg_rating, 1),
        "form": ReviewForm(),
        "variants": advert.variants.prefetch_related('images').all(),
        "similar_products": similar,
        "recently_viewed": recently_viewed,
        "seller_pos": seller_pos,
        "seller_neg": seller_neg,
        "seller_reports": seller_reports,
        "trust_score": trust_score,
        "user_seller_review": user_seller_review,
        "show_sidebar": False,
    })


@login_required
def save_advert(request, advert_id):
    advert = get_object_or_404(Advert, id=advert_id)
    SavedItem.objects.get_or_create(user=request.user, advert=advert)
    return HttpResponsePermanentRedirect(advert.get_absolute_url())


@login_required
def saved_list(request):
    saved = SavedItem.objects.filter(user=request.user).select_related("advert")
    return render(request, "saved_items.html", {"saved": saved})


def offer_detail(request, offer_id):
    offer = get_object_or_404(Offer, id=offer_id)
    return render(request, "offer_detail.html", {"offer": offer})


@login_required
def edit_review(request, review_id):
    review = get_object_or_404(Review, id=review_id, user=request.user)
    if request.method == "POST":
        form = ReviewForm(request.POST, request.FILES, instance=review)
        if form.is_valid():
            form.save()
            return redirect(review.advert.get_absolute_url())
    else:
        form = ReviewForm(instance=review)
    return render(request, "edit_review.html", {"form": form, "review": review})


@login_required
def delete_review(request, review_id):
    review = get_object_or_404(Review, id=review_id, user=request.user)
    advert_url = review.advert.get_absolute_url()
    review.delete()
    return redirect(advert_url)


# ---------------------------------------------------------------------------
# 301 redirect helpers — preserve old URLs permanently
# ---------------------------------------------------------------------------

def redirect_old_advert_url(request, advert_id, advert_slug):
    """
    /products/products/<int:advert_id>/<slug:advert_slug>/
    → 301 to /listings/<canonical-slug>/

    Always look up by ID (most reliable) and redirect to the current slug,
    handling cases where the slug may have been corrected since the link was made.
    """
    advert = get_object_or_404(Advert, id=advert_id)
    return HttpResponsePermanentRedirect(advert.get_absolute_url())


def redirect_old_advert_id_url(request, advert_id):
    """
    /products/products/<int:advert_id>/
    → 301 to /listings/<slug>/
    """
    advert = get_object_or_404(Advert, id=advert_id)
    return HttpResponsePermanentRedirect(advert.get_absolute_url())


def redirect_old_category_url(request, category_slug):
    """
    /products/products/category/<slug>/
    → 301 to /listings/category/<slug>/
    """
    from django.urls import reverse
    return HttpResponsePermanentRedirect(
        reverse('product_list_by_category', kwargs={'category_slug': category_slug})
    )
