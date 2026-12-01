from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Count, Avg
from django.db.models.functions import TruncMonth, TruncDate
from django.utils import timezone

from .forms import SellerProfileForm, AdvertForm, ShopImageForm, ShopSettingsForm
from .models import SellerProfile, Advert, AdvertImage, AdvertVariant, VariantImage, Shop, ShopImage
from customers.models import Review, SavedItem
from customers.forms import ReviewForm
from messaging.models import Message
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

    adverts = Advert.objects.filter(shop=shop).select_related('shop', 'seller').prefetch_related('images')
    reviews = Review.objects.filter(advert__shop=shop).select_related("advert", "user")
    total_listings = adverts.count()
    active_ads = adverts.filter(active=True).count()
    draft_ads = total_listings - active_ads
    total_saves = SavedItem.objects.filter(advert__shop=shop).count()
    total_messages = Message.objects.filter(advert__shop=shop).count()
    avg_rating = round(reviews.aggregate(avg=Avg('rating'))['avg'] or 0, 1)

    is_owner = request.user.is_authenticated and request.user == shop.seller

    return render(request, "my_shop.html", {
        "shop": shop,
        "adverts": adverts,
        "reviews": reviews,
        "is_owner": is_owner,
        "show_sidebar": is_owner,
        "total_listings": total_listings,
        "active_ads": active_ads,
        "draft_ads": draft_ads,
        "total_saves": total_saves,
        "total_messages": total_messages,
        "avg_rating": avg_rating,
    })


def my_adverts(request):
    status = request.GET.get("status")
    adverts = Advert.objects.filter(seller=request.user).select_related('shop', 'seller').prefetch_related('images')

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
    adverts = Advert.objects.filter(seller=request.user)
    reviews = Review.objects.filter(advert__in=adverts).select_related("user", "advert")
    # Mark feedback as read by stamping the session
    from django.utils import timezone
    request.session['last_feedback_check'] = timezone.now().isoformat()
    return render(request, "feedback.html", {"reviews": reviews})


@login_required
def performance(request, seller_id):
    shop = get_object_or_404(Shop, seller__id=seller_id)

    if request.user.id != seller_id:
        return redirect('home')

    adverts = shop.adverts.all().prefetch_related('reviews', 'images')
    total_listings = adverts.count()
    active_ads = adverts.filter(active=True).count()
    draft_ads = total_listings - active_ads

    total_saves = SavedItem.objects.filter(advert__shop=shop).count()
    total_messages = Message.objects.filter(advert__shop=shop).count()

    all_reviews = Review.objects.filter(advert__shop=shop).select_related('advert', 'user')
    total_reviews = all_reviews.count()
    avg_rating = round(all_reviews.aggregate(a=Avg('rating'))['a'] or 0, 1)
    avg_reviews_per_ad = round(total_reviews / total_listings, 1) if total_listings else 0
    avg_saves_per_ad = round(total_saves / total_listings, 1) if total_listings else 0

    advert_data = []
    for a in adverts:
        rev_count = a.reviews.count()
        rev_avg = a.reviews.aggregate(a=Avg('rating'))['a'] or 0
        saves_count = SavedItem.objects.filter(advert=a).count()
        msg_count = Message.objects.filter(advert=a).count()

        advert_data.append({
            'pk': a.pk,
            'title': a.title,
            'url': a.get_absolute_url(),
            'price': float(a.price),
            'active': a.active,
            'views': 0,
            'saves': saves_count,
            'offers': 0,
            'messages': msg_count,
            'reviews': rev_count,
            'avg_rating': round(float(rev_avg), 1),
            'save_rate': 0,
        })

    top_adverts = sorted(advert_data, key=lambda x: x['saves'], reverse=True)[:5]

    rating_dist = [0, 0, 0, 0, 0]
    for r in all_reviews:
        if 1 <= r.rating <= 5:
            rating_dist[r.rating - 1] += 1

    cat_data = (
        adverts.filter(subcategory__isnull=False)
        .values('subcategory__name')
        .annotate(count=Count('id'))
        .order_by('-count')[:6]
    )
    cat_labels = [d['subcategory__name'] for d in cat_data]
    cat_counts = [d['count'] for d in cat_data]

    insights = []
    if total_saves == 0 and total_messages == 0 and total_reviews == 0:
        insights.append({'type': 'info', 'msg': 'Your shop is live, but there is not yet enough activity to generate meaningful trends.'})
    if total_saves > 0:
        insights.append({'type': 'success', 'msg': f'{total_saves} saved items show buyer interest in your listings.'})
    if draft_ads > 0:
        insights.append({'type': 'secondary', 'msg': f'{draft_ads} draft listing{"s" if draft_ads > 1 else ""} are not visible to buyers. Publish them for more reach.'})
    if avg_rating >= 4.5 and total_reviews >= 3:
        insights.append({'type': 'success', 'msg': f'Excellent rating of {avg_rating}★ — highlight this in your shop description!'})
    elif avg_rating < 3.5 and total_reviews >= 2:
        insights.append({'type': 'danger', 'msg': f'Average rating is {avg_rating}★ — review comments can help improve product quality and descriptions.'})

    sales_months = adverts.annotate(month=TruncMonth('created_at')).values('month').annotate(count=Count('id')).order_by('month')
    months = [d['month'].strftime('%b %Y') for d in sales_months]
    sales_data = [d['count'] for d in sales_months]

    thirty_days_ago = timezone.now() - timezone.timedelta(days=29)
    saved_activity = SavedItem.objects.filter(advert__shop=shop, saved_at__gte=thirty_days_ago)
    saved_activity = saved_activity.annotate(day=TruncDate('saved_at')).values('day').annotate(count=Count('id')).order_by('day')
    user_dates = [d['day'].strftime('%b %d') for d in saved_activity]
    user_counts = [d['count'] for d in saved_activity]

    total_sales = round(sum(float(a.price) for a in adverts), 2)
    forecast = round(total_sales * 1.05, 2)
    new_listings_last_30 = adverts.filter(created_at__gte=thirty_days_ago).count()

    extracted_text = None
    if request.method == 'POST' and request.FILES.get('document'):
        document = request.FILES['document']
        if document.name.lower().endswith('.txt'):
            extracted_text = document.read().decode('utf-8', errors='replace')
        else:
            extracted_text = 'Document text extraction is not enabled in this deployment for PDF or image files.'

    context = {
        'shop': shop,
        'total_sales': total_sales,
        'forecast': forecast,
        'months': months,
        'sales_data': sales_data,
        'user_dates': user_dates,
        'user_counts': user_counts,
        'extracted_text': extracted_text,
        'total_saves': total_saves,
        'total_listings': total_listings,
        'active_ads': active_ads,
        'draft_ads': draft_ads,
        'total_reviews': total_reviews,
        'avg_rating': avg_rating,
        'avg_reviews_per_ad': avg_reviews_per_ad,
        'avg_saves_per_ad': avg_saves_per_ad,
        'new_listings_last_30': new_listings_last_30,
        'total_messages': total_messages,
        'top_adverts': top_adverts,
        'rating_dist': rating_dist,
        'cat_labels': cat_labels,
        'cat_counts': cat_counts,
        'insights': insights,
        'show_sidebar': False,  # analytics uses full-width layout
    }
    return render(request, "performance.html", context)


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




# ---------------------------------------------------------------------------
# Public shop page  →  /shops/<slug>/
# Distinct from the seller dashboard (my_shop).  No login required.
# Owners see the same page but also get edit/manage buttons via is_owner.
# ---------------------------------------------------------------------------

def public_shop(request, shop_slug):
    shop = get_object_or_404(Shop, slug=shop_slug)

    adverts = (Advert.objects.filter(shop=shop, active=True)
               .select_related('shop', 'seller')
               .prefetch_related('images', 'saveditem_set', 'likes'))
    reviews = Review.objects.filter(advert__shop=shop).select_related('advert', 'user')
    total_listings = adverts.count()
    active_ads = total_listings
    draft_ads = Advert.objects.filter(shop=shop, active=False).count()
    total_saves = SavedItem.objects.filter(advert__shop=shop).count()
    total_messages = Message.objects.filter(advert__shop=shop).count()
    avg_rating = round(reviews.aggregate(avg=Avg('rating'))['avg'] or 0, 1)

    is_owner = request.user.is_authenticated and request.user == shop.seller

    return render(request, 'sellers/shop_public.html', {
        'shop': shop,
        'adverts': adverts,
        'reviews': reviews,
        'is_owner': is_owner,
        'show_sidebar': False,
        'total_listings': total_listings,
        'active_ads': active_ads,
        'draft_ads': draft_ads,
        'total_saves': total_saves,
        'total_messages': total_messages,
        'avg_rating': avg_rating,
    })


def redirect_old_my_shop(request, seller_id):
    """
    301 from /seller/my-shop/<int:seller_id>/ → /shops/<shop-slug>/
    Owners are redirected to the public page too; they can click through to
    their dashboard from there.
    """
    from django.http import HttpResponsePermanentRedirect
    from django.urls import reverse
    seller_profile = get_object_or_404(SellerProfile, id=seller_id)
    shop = get_object_or_404(Shop, seller=seller_profile.user)
    return HttpResponsePermanentRedirect(
        reverse('public_shop', kwargs={'shop_slug': shop.slug})
    )
