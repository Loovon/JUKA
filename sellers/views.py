from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from .forms import SellerProfileForm
from .models import SellerProfile
from .forms import AdvertForm
from .models import Advert, AdvertImage, AdvertVariant
from sellers.models import VariantImage
from django.shortcuts import render, get_object_or_404
from .models import Shop
from customers.models import Review
from customers.forms import ReviewForm
from .models import Shop, ShopImage
from .forms import ShopImageForm
from .forms import ShopSettingsForm
from google.cloud import bigquery
from google.analytics.data_v1beta import BetaAnalyticsDataClient
from google.analytics.data_v1beta.types import RunReportRequest
from google.cloud import aiplatform
from django.contrib import messages
from categories.models import Category


@login_required
def setup_seller_profile(request):
    try:
        profile = SellerProfile.objects.get(user=request.user)
    except SellerProfile.DoesNotExist:
        profile = None

    if request.method == "POST":
        form = SellerProfileForm(request.POST, instance=profile)
        if form.is_valid():
            seller_profile = form.save(commit=False)
            seller_profile.user = request.user
            seller_profile.save()

            request.user.role = "seller"
            request.user.save(update_fields=["role"])

            messages.success(request, "Your seller profile and shop were created successfully!")

            # ✅ auto-create or get shop tied to this user
            shop, created = Shop.objects.get_or_create(seller=request.user)

            # Always sync shop with latest profile info
            shop.shop_name = seller_profile.store_name or f"{request.user.username}'s Shop"
            shop.description = seller_profile.store_description
            shop.email = request.user.email
            shop.phone = seller_profile.phone_number
            shop.address = seller_profile.address
            shop.save()

            # ✅ mark user as seller (so navbar updates)
            if not hasattr(request.user, "is_seller") or not request.user.is_seller:
                request.user.is_seller = True
                request.user.save(update_fields=["is_seller"])

        return redirect("my_shop", seller_id=seller_profile.id)
    else:
        form = SellerProfileForm(instance=profile)

    return render(request, "setup_seller.html", {"form": form})


@login_required
@login_required
def create_advert(request):
    if request.user.role != "seller":
        return redirect('setup_seller_profile')

    if request.method == "POST":
        form = AdvertForm(request.POST, request.FILES)

        if form.is_valid():
            advert = form.save(commit=False)
            advert.seller = request.user
            advert.shop = request.user.shop
            advert.save()

            # Gallery images
            gallery_images = request.FILES.getlist('gallery_images')
            for img in gallery_images:
                AdvertImage.objects.create(advert=advert, image=img)

            # If no main image, promote first gallery image
            if not advert.image:
                first = advert.images.first()
                if first:
                    advert.image = first.image
                    advert.save(update_fields=['image'])

            # Multiple variants
            sizes = request.POST.getlist("variant_size[]")
            colors = request.POST.getlist("variant_color[]")
            types = request.POST.getlist("variant_type[]")
            prices = request.POST.getlist("variant_price[]")
            stocks = request.POST.getlist("variant_stock[]")
            images = request.FILES.getlist("variant_image[]")

            for i in range(len(prices)):
                if prices[i]:
                    stock_val = stocks[i] if i < len(stocks) else ""
                    # First image from variant_image[] is the main variant image
                    main_img = images[i] if i < len(images) else None
                    variant = AdvertVariant.objects.create(
                        advert=advert,
                        size=sizes[i] if i < len(sizes) else "",
                        color=colors[i] if i < len(colors) else "",
                        type=types[i] if i < len(types) else "",
                        price=prices[i],
                        stock=int(stock_val) if stock_val.strip() else 0,
                        image=main_img
                    )
                    # Additional variant gallery images
                    extra_key = f"variant_images_{i}[]"
                    for extra_img in request.FILES.getlist(extra_key):
                        VariantImage.objects.create(variant=variant, image=extra_img)

            messages.success(request, "Advert created successfully.")
            return redirect("my_adverts")

        # form invalid — errors will render in template

    else:
        form = AdvertForm()

    return render(request, 'create_advert.html', {'form': form})



def my_shop(request, seller_id):
    seller_profile = get_object_or_404(SellerProfile, id=seller_id)
    shop = get_object_or_404(Shop, seller=seller_profile.user)

    adverts = Advert.objects.filter(shop=shop)
    reviews = Review.objects.filter(advert__shop=shop).select_related("advert", "user")

    is_owner = request.user.is_authenticated and request.user == shop.seller

    return render(request, "my_shop.html", {
        "shop": shop,
        "adverts": adverts,
        "reviews": reviews,
        "is_owner": is_owner,
        "show_sidebar": is_owner,
    })


def my_adverts(request):
    status = request.GET.get("status")
    adverts = Advert.objects.filter(seller=request.user)

    if status == "active":
        adverts = adverts.filter(active=True)
    elif status == "draft":
        adverts = adverts.filter(active=False)
    return render(request, "my_adverts.html", {
        "adverts": adverts,
        "show_sidebar": True  # 👈 ensure sidebar is included
    })


from django.http import JsonResponse


def get_subcategories(request, parent_id):
    subcategories = Category.objects.filter(parent_id=parent_id)

    data = [
        {
            "id": item.id,
            "name": item.name
        }
        for item in subcategories
    ]

    return JsonResponse(data, safe=False)


@login_required
def create_subcategory(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    parent_id = request.POST.get("parent_id")
    name = request.POST.get("name", "").strip()

    if not name:
        return JsonResponse({"error": "Name is required"}, status=400)

    if not parent_id:
        return JsonResponse({"error": "Parent category is required"}, status=400)

    try:
        parent = Category.objects.get(id=parent_id)
    except Category.DoesNotExist:
        return JsonResponse({"error": "Parent category not found"}, status=404)

    # Avoid duplicates under the same parent
    subcategory, created = Category.objects.get_or_create(name=name, parent=parent)

    return JsonResponse({
        "id": subcategory.id,
        "name": subcategory.name,
        "created": created
    })


@login_required
def edit_advert(request, pk):
    advert = get_object_or_404(Advert, pk=pk, seller=request.user)

    if request.method == "POST":
        form = AdvertForm(request.POST, request.FILES, instance=advert)
        if form.is_valid():
            form.save()

            # Handle new gallery images
            gallery_images = request.FILES.getlist('gallery_images')
            for img in gallery_images:
                AdvertImage.objects.create(advert=advert, image=img)

            # Handle deleted gallery images
            delete_ids = request.POST.getlist('delete_gallery_image')
            if delete_ids:
                AdvertImage.objects.filter(id__in=delete_ids, advert=advert).delete()

            # If no main image, promote first gallery image
            if not advert.image:
                first = advert.images.first()
                if first:
                    advert.image = first.image
                    advert.save(update_fields=['image'])

            # Handle new variants
            sizes = request.POST.getlist("variant_size[]")
            colors = request.POST.getlist("variant_color[]")
            types = request.POST.getlist("variant_type[]")
            prices = request.POST.getlist("variant_price[]")
            stocks = request.POST.getlist("variant_stock[]")
            variant_images = request.FILES.getlist("variant_image[]")

            for i in range(len(prices)):
                if prices[i]:
                    stock_val = stocks[i] if i < len(stocks) else ""
                    main_img = variant_images[i] if i < len(variant_images) else None
                    variant = AdvertVariant.objects.create(
                        advert=advert,
                        size=sizes[i] if i < len(sizes) else "",
                        color=colors[i] if i < len(colors) else "",
                        type=types[i] if i < len(types) else "",
                        price=prices[i],
                        stock=int(stock_val) if stock_val.strip() else 0,
                        image=main_img
                    )
                    extra_key = f"variant_images_{i}[]"
                    for extra_img in request.FILES.getlist(extra_key):
                        VariantImage.objects.create(variant=variant, image=extra_img)

            # Handle deleted variants
            delete_variant_ids = request.POST.getlist('delete_variant')
            if delete_variant_ids:
                AdvertVariant.objects.filter(id__in=delete_variant_ids, advert=advert).delete()

            messages.success(request, "Advert updated successfully.")
            return redirect("my_adverts")
    else:
        form = AdvertForm(instance=advert)

    return render(request, "edit_advert.html", {"form": form, "advert": advert})


@login_required
def toggle_advert_status(request, pk):
    advert = get_object_or_404(Advert, pk=pk, seller=request.user)
    advert.active = not advert.active
    advert.save()
    return redirect("my_adverts")


@login_required
def delete_advert(request, pk):
    advert = get_object_or_404(Advert, pk=pk, seller=request.user)

    if request.method == "POST":
        advert.delete()
        messages.success(request, "Advert deleted successfully.")
        return redirect("my_adverts")

    return render(request, "delete_advert_confirm.html", {"advert": advert})


@login_required
def feedback(request):
    # all reviews for products belonging to this seller
    adverts = Advert.objects.filter(seller=request.user)  # adjust if your relation is different
    reviews = Review.objects.filter(advert__in=adverts).select_related("user", "advert")

    return render(request, "feedback.html", {"reviews": reviews})


@login_required
def performance(request, seller_id):
    from django.db.models import Sum, Count, Avg
    from django.db.models import Q

    shop = get_object_or_404(Shop, seller__id=seller_id)

    # Only the shop owner can view
    if request.user.id != int(seller_id):
        return redirect('home')

    adverts = shop.adverts.all().prefetch_related('reviews', 'images')

    # ── Shop-level totals ──────────────────────────────────────
    def safe_sum(field):
        try:
            return adverts.aggregate(t=Sum(field))['t'] or 0
        except Exception:
            return 0

    total_views    = safe_sum('views')
    total_saves    = safe_sum('saves')
    total_offers   = safe_sum('offer_clicks')
    total_listings = adverts.count()
    active_ads     = adverts.filter(active=True).count()
    draft_ads      = adverts.filter(active=False).count()

    # Reviews & ratings
    all_reviews = Review.objects.filter(advert__shop=shop).select_related('advert', 'user')
    total_reviews = all_reviews.count()
    avg_rating = all_reviews.aggregate(a=Avg('rating'))['a'] or 0
    avg_rating = round(avg_rating, 1)

    # Saved items count
    from customers.models import SavedItem
    total_saved_items = SavedItem.objects.filter(advert__shop=shop).count()

    # Messages / conversations about this shop's adverts
    from messaging.models import Message
    total_messages = Message.objects.filter(advert__shop=shop).count()

    # ── Per-advert breakdown ───────────────────────────────────
    advert_data = []
    for a in adverts:
        rev_count = a.reviews.count()
        rev_avg = a.reviews.aggregate(a=Avg('rating'))['a'] or 0
        saves_count = SavedItem.objects.filter(advert=a).count()
        msg_count = Message.objects.filter(advert=a).count()
        try:
            views = a.views
            offers = a.offer_clicks
        except Exception:
            views = 0
            offers = 0
        save_rate = round((saves_count / views * 100), 1) if views > 0 else 0
        advert_data.append({
            'pk': a.pk,
            'title': a.title,
            'price': float(a.price),
            'active': a.active,
            'views': views,
            'saves': saves_count,
            'offers': offers,
            'messages': msg_count,
            'reviews': rev_count,
            'avg_rating': round(float(rev_avg), 1),
            'save_rate': save_rate,
        })
    advert_data.sort(key=lambda x: x['views'], reverse=True)

    # ── Chart data ─────────────────────────────────────────────
    top5 = advert_data[:5]
    chart_labels  = [d['title'][:18] for d in top5]
    chart_views   = [d['views']   for d in top5]
    chart_saves   = [d['saves']   for d in top5]
    chart_offers  = [d['offers']  for d in top5]
    chart_msgs    = [d['messages'] for d in top5]
    chart_reviews = [d['reviews'] for d in top5]

    # Rating distribution (1–5 stars)
    rating_dist = [0, 0, 0, 0, 0]
    for r in all_reviews:
        if 1 <= r.rating <= 5:
            rating_dist[r.rating - 1] += 1

    # Category breakdown
    from django.db.models import Count as DCount
    cat_data = (
        adverts.filter(subcategory__isnull=False)
        .values('subcategory__name')
        .annotate(count=DCount('id'))
        .order_by('-count')[:6]
    )
    cat_labels = [d['subcategory__name'] for d in cat_data]
    cat_counts = [d['count'] for d in cat_data]

    # ── Insights ───────────────────────────────────────────────
    insights = []
    if total_views == 0:
        insights.append({'type': 'info', 'msg': 'No views yet — share your shop link to get your first visitors.'})
    if total_saves > 0 and total_offers == 0:
        insights.append({'type': 'warning', 'msg': f'{total_saves} saves but 0 offer clicks — buyers are interested. Consider lowering prices or adding more detail.'})
    if draft_ads > 0:
        insights.append({'type': 'secondary', 'msg': f'{draft_ads} draft listing{"s" if draft_ads > 1 else ""} not visible to buyers. Publish them for more reach.'})
    if total_views > 0:
        conv = round(total_offers / total_views * 100, 1)
        insights.append({'type': 'success', 'msg': f'Offer conversion rate: {conv}% of viewers clicked to make an offer.'})
    if avg_rating >= 4.5 and total_reviews >= 3:
        insights.append({'type': 'success', 'msg': f'Excellent rating of {avg_rating}★ — highlight this in your shop description!'})
    elif avg_rating < 3.5 and total_reviews >= 2:
        insights.append({'type': 'danger', 'msg': f'Average rating is {avg_rating}★ — read your reviews and improve product quality or descriptions.'})

    context = {
        'shop': shop,
        'total_views': total_views,
        'total_saves': total_saves,
        'total_offers': total_offers,
        'total_listings': total_listings,
        'active_ads': active_ads,
        'draft_ads': draft_ads,
        'total_reviews': total_reviews,
        'avg_rating': avg_rating,
        'total_saved_items': total_saved_items,
        'total_messages': total_messages,
        'advert_data': advert_data,
        'chart_labels': chart_labels,
        'chart_views': chart_views,
        'chart_saves': chart_saves,
        'chart_offers': chart_offers,
        'chart_msgs': chart_msgs,
        'chart_reviews': chart_reviews,
        'rating_dist': rating_dist,
        'cat_labels': cat_labels,
        'cat_counts': cat_counts,
        'insights': insights,
        'show_sidebar': True,
    }
    return render(request, "performance.html", context)


#
@login_required
def settings(request):
    shop = get_object_or_404(Shop, seller=request.user)

    if request.method == "POST":
        form = ShopSettingsForm(request.POST, request.FILES, instance=shop)
        if form.is_valid():
            form.save()
            return redirect("settings")  # refresh after save
    else:
        form = ShopSettingsForm(instance=shop)

    return render(request, "settings.html", {"form": form})


@login_required
def upload_shop_images(request, shop_id):
    shop = get_object_or_404(Shop, id=shop_id)

    # Only allow shop owner
    if request.user != shop.seller:
        return redirect("my_shop", seller_id=request.user.sellerprofile.id)

    if request.method == "POST":
        files = request.FILES.getlist("image")
        if files:
            for f in files:
                ShopImage.objects.create(shop=shop, image=f)
            return redirect("my_shop", seller_id=request.user.sellerprofile.id)
        else:
            # Optional: show a message if no files were uploaded
            messages.error(request, "No file selected.")
    else:
        form = ShopImageForm()

    return render(request, "upload_shop_images.html", {"form": form, "shop": shop})


@login_required
def delete_shop_image(request, image_id):
    image = get_object_or_404(ShopImage, id=image_id)

    # Only allow the shop owner
    if request.user != image.shop.seller:
        return redirect("my_shop", seller_id=request.user.sellerprofile.id)

    if request.method == "POST":
        image.delete()
        messages.success(request, "Image deleted successfully.")
        return redirect("my_shop", seller_id=request.user.sellerprofile.id)

    return render(request, "confirm_delete_image.html", {"image": image})


@login_required
def edit_shop_image(request, image_id):
    image = get_object_or_404(ShopImage, id=image_id)

    # Only allow shop owner
    if request.user != image.shop.seller:
        return redirect("my_shop", seller_id=request.user.sellerprofile.id)

    if request.method == "POST":
        form = ShopImageForm(request.POST, request.FILES, instance=image)
        if form.is_valid():
            form.save()
            messages.success(request, "Image updated successfully.")
            return redirect("my_shop", seller_id=request.user.sellerprofile.id)
    else:
        form = ShopImageForm(instance=image)

    return render(request, "edit_shop_image.html", {"form": form, "image": image})


def get_sales_data():
    client = bigquery.Client()
    query = """
            SELECT FORMAT_DATE('%b', date) AS month, SUM(amount) AS sales
            FROM `your_project.sales`
            GROUP BY month
            ORDER BY MIN (date) \
            """
    results = client.query(query).result()
    months, sales = [], []
    for row in results:
        months.append(row.month)
        sales.append(row.sales)
    return months, sales


from google.cloud import aiplatform


def get_sales_forecast():
    aiplatform.init(project="your_project", location="us-central1")
    model = aiplatform.Model("projects/your_project/locations/us-central1/models/YOUR_MODEL_ID")
    prediction = model.predict(instances=[{"month": "2025-09", "features": {...}}])
    return prediction


from google.analytics.data_v1beta import BetaAnalyticsDataClient
from google.analytics.data_v1beta.types import RunReportRequest


def get_analytics_data():
    client = BetaAnalyticsDataClient()
    request = RunReportRequest(
        property="properties/468804578",
        dimensions=[{"name": "date"}],
        metrics=[{"name": "activeUsers"}],
        date_ranges=[{"start_date": "30daysAgo", "end_date": "today"}],
    )
    response = client.run_report(request)
    return [(row.dimension_values[0].value, row.metric_values[0].value) for row in response.rows]


from google.cloud import vision


def extract_text_from_image(image_path):
    client = vision.ImageAnnotatorClient()
    with open(image_path, "rb") as f:
        content = f.read()
    image = vision.Image(content=content)
    response = client.document_text_detection(image=image)
    return response.full_text_annotation.text


from google.cloud import documentai_v1 as documentai


def parse_document(file_path):
    client = documentai.DocumentProcessorServiceClient()
    name = "projects/YOUR_PROJECT/locations/us/processors/YOUR_PROCESSOR_ID"
    with open(file_path, "rb") as f:
        document = {"content": f.read(), "mime_type": "application/pdf"}
    result = client.process_document(request={"name": name, "raw_document": document})
    return result.document.text
