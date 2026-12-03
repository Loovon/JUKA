from django.shortcuts import render
from django.http import HttpResponse
from django.contrib import messages
import logging
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import redirect
from django.db.models import Q, Count, F
from django.utils import timezone
from sellers.models import Advert
from django.conf import settings
from products.models import Product
from categories.models import Category
from customers.models import SavedItem






def home(request):
    from django.core.paginator import Paginator
    from django.core.cache import cache

    # Cache only anonymous listing pages. Include the page in the key and keep
    # a deterministic order so repeated requests never reshuffle products.
    try:
        page_num = max(1, int(request.GET.get('page', 1)))
    except (TypeError, ValueError):
        page_num = 1
    cache_key = f'home:v2:page:{page_num}'
    cached_page = cache.get(cache_key) if not request.user.is_authenticated else None

    if cached_page is None:
        adverts_qs = (
            Advert.objects.filter(active=True)
            .select_related('shop', 'seller')
            .prefetch_related('images')
            .annotate(saved_count=Count('saveditem', distinct=True), like_count=Count('likes', distinct=True))
            .order_by('-created_at', '-pk')
        )
        page_obj = Paginator(adverts_qs, 24).get_page(page_num)
        adverts = list(page_obj.object_list)
        if not request.user.is_authenticated:
            cache.set(cache_key, (adverts, page_obj), 45)
    else:
        adverts, page_obj = cached_page

    return render(request, "home.html", {
        "adverts": adverts,
        "page_obj": page_obj,
        "show_sidebar": True,
    })

def show_map(request):
    return render(request, 'map.html', {
        'GOOGLE_MAPS_API_KEY': settings.GOOGLE_MAPS_API_KEY,
        "show_sidebar": True,
        "meta_robots": "noindex, follow",
    })


def profile_page(request):
    adverts = Advert.objects.filter(seller=request.user) if request.user.is_authenticated else None
    return render(request, "profile.html", {"user": request.user, "adverts": adverts})

def notifications(request):
    return render(request, "notifications.html")


def privacy_policy(request):
    return render(request, "privacy_policy.html")


def terms(request):
    return render(request, "terms.html")


def search_results(request):
    query = request.GET.get("q", "").strip()

    # Build optimised queryset
    results = Advert.objects.filter(active=True).select_related('shop', 'seller', 'subcategory', 'parent_category').prefetch_related('images')

    if query:
        # Split query into tokens for broader matching
        tokens = [t for t in query.split() if len(t) >= 2]
        if tokens:
            from functools import reduce
            import operator
            # Each token must match at least one field
            token_filters = []
            for token in tokens:
                token_filters.append(
                    Q(title__icontains=token) |
                    Q(description__icontains=token) |
                    Q(subcategory__name__icontains=token) |
                    Q(parent_category__name__icontains=token) |
                    Q(shop__shop_name__icontains=token) |
                    Q(color__icontains=token) |
                    Q(type__icontains=token) |
                    Q(size__icontains=token)
                )
            combined = reduce(operator.or_, token_filters)
            results = results.filter(combined)
        else:
            results = results.filter(
                Q(title__icontains=query) |
                Q(description__icontains=query)
            )

    # Price filter
    min_price = request.GET.get("min_price", "").strip()
    max_price = request.GET.get("max_price", "").strip()
    if min_price:
        try: results = results.filter(price__gte=float(min_price))
        except ValueError: pass
    if max_price:
        try: results = results.filter(price__lte=float(max_price))
        except ValueError: pass

    # Condition filter
    condition = request.GET.get("condition", "").strip()
    if condition:
        results = results.filter(type__iexact=condition)

    # Location filter
    location = request.GET.get("location", "").strip()
    if location:
        results = results.filter(shop__location__icontains=location)

    # Category filter
    category_id = request.GET.get("category", "").strip()
    if category_id:
        try: results = results.filter(subcategory_id=int(category_id))
        except ValueError: pass

    # Order by save count (most popular first) then newest
    results = results.annotate(
        saved_count=Count('saveditem', distinct=True),
        like_count=Count('likes', distinct=True),
        save_count=Count('saveditem', distinct=True),
    ).order_by('-save_count', '-created_at', '-pk')

    # Pagination
    from django.core.paginator import Paginator
    paginator = Paginator(results, 24)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    categories = Category.objects.filter(parent__isnull=True).prefetch_related('children')

    return render(request, "search_results.html", {
        "query": query,
        "results": page_obj.object_list,
        "page_obj": page_obj,
        "total_count": paginator.count,
        "categories": categories,
        "show_sidebar": False,
        "meta_robots": "noindex, follow",
    })

def product_list(request):
    category = request.GET.get('category')
    if category:
        products = Advert.objects.filter(category=category)
    else:
        products = Advert.objects.all()
    return render(request, "product_list.html", {"products": products, "selected_category": category})





def hottest_deals(request):
    """
    Hottest Deals — ranked by a weighted engagement score:
      score = (saves × 3) + (likes × 2) + (orders × 5) + (views × 1)
    Personalised further for authenticated users: adverts in categories
    they have previously saved or viewed are boosted to the top section.
    Falls back gracefully when activity data is sparse.
    """
    from django.core.paginator import Paginator
    from customers.models import AdvertLike, ProductView
    from orders.models import Order

    # Build base queryset with engagement counts
    adverts_qs = (
        Advert.objects.filter(active=True)
        .select_related('shop', 'seller')
        .prefetch_related('images', 'saveditem_set', 'likes')
        .annotate(
            saved_count=Count('saveditem', distinct=True),
            like_count=Count('likes', distinct=True),
            order_count=Count('orders', distinct=True),
            view_count=Count('page_views', distinct=True),
        )
        .order_by(
            # Weighted score: saves×3 + likes×2 + orders×5 + views×1
            # Django doesn't support arithmetic in order_by directly,
            # so we bring the scoring into Python after a capped queryset.
        )
    )

    # Compute score in Python — cap at 200 adverts to avoid heavy scans
    adverts_list = list(adverts_qs[:200])
    for a in adverts_list:
        a._score = (
            (a.saved_count * 3) +
            (a.like_count * 2) +
            (a.order_count * 5) +
            (a.view_count * 1)
        )
    adverts_list.sort(key=lambda a: a._score, reverse=True)

    # Personalise: if logged in, surface adverts from preferred categories first
    preferred_category_ids = set()
    if request.user.is_authenticated:
        preferred_category_ids = set(
            SavedItem.objects.filter(user=request.user)
            .values_list('advert__subcategory_id', flat=True)
            .exclude(advert__subcategory_id=None)[:20]
        )

    if preferred_category_ids:
        personal = [a for a in adverts_list if getattr(a.subcategory, 'id', None) in preferred_category_ids]
        rest = [a for a in adverts_list if a not in personal]
        adverts_list = personal + rest

    paginator = Paginator(adverts_list, 24)
    page_obj = paginator.get_page(request.GET.get('page', 1))

    # Recently added — separate section on page 1
    recent = (
        Advert.objects.filter(active=True)
        .select_related('shop', 'seller')
        .prefetch_related('images')
        .annotate(
            saved_count=Count('saveditem', distinct=True),
            like_count=Count('likes', distinct=True),
        )
        .order_by('-created_at')[:8]
    )

    return render(request, 'hottest_deals.html', {
        'adverts': page_obj.object_list,
        'page_obj': page_obj,
        'recent': recent,
        'show_sidebar': False,
    })


def how_to_sell(request):
    """Seller guide — public page explaining the selling process on JUKA."""
    return render(request, 'how_to_sell.html', {
        'show_sidebar': False,
    })
