import logging
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.db import models
from django.db.models import Q
from django.http import JsonResponse
from django.contrib.auth import get_user_model

from .models import Message, Notification
from sellers.models import Advert, AdvertVariant
User = get_user_model()
logger = logging.getLogger(__name__)


@login_required
def inbox(request):
    qs = (
        Message.objects.filter(Q(sender=request.user) | Q(receiver=request.user))
        .select_related("sender", "receiver", "advert")
        .order_by("-timestamp")
    )

    conversations = {}
    for msg in qs:
        other_user = msg.receiver if msg.sender == request.user else msg.sender
        advert_key = msg.advert.id if msg.advert else 0
        key = (other_user.id, advert_key)
        if key not in conversations:
            conversations[key] = msg

    return render(request, "inbox.html", {"threads": conversations.values()})


@login_required
def conversation(request, user_id, advert_id):
    other_user = get_object_or_404(User, id=user_id)
    advert = get_object_or_404(Advert, id=advert_id)

    # Can't chat with yourself — but show a helpful message instead of silent redirect
    if other_user == request.user:
        return render(request, "conversation.html", {
            "self_chat": True,
            "advert": advert,
            "other_user": other_user,
            "messages": [],
            "display_image": advert.image.url if advert.image else None,
            "display_price": advert.price,
            "variant_label": None,
            "selected_variant": None,
        })

    # Pick up selected variant from query string
    variant_id = request.GET.get("variant") or request.POST.get("variant_id")
    selected_variant = None
    if variant_id:
        try:
            selected_variant = AdvertVariant.objects.get(id=variant_id, advert=advert)
        except AdvertVariant.DoesNotExist:
            pass

    # Resolve display image: variant image → advert image → first gallery image
    if selected_variant and selected_variant.image:
        display_image = selected_variant.image.url
    elif advert.image:
        display_image = advert.image.url
    else:
        first_gallery = advert.images.first()
        display_image = first_gallery.image.url if first_gallery else None

    display_price = selected_variant.price if selected_variant else advert.price

    variant_label = None
    if selected_variant:
        parts = [p for p in [selected_variant.size, selected_variant.color, selected_variant.type] if p]
        variant_label = " · ".join(parts) if parts else "Variant"

    # Fetch messages for this advert thread
    messages = Message.objects.filter(
        sender__in=[request.user, other_user],
        receiver__in=[request.user, other_user],
        advert=advert
    ).order_by("timestamp")

    # Mark messages from other_user as read
    Message.objects.filter(
        sender=other_user,
        receiver=request.user,
        advert=advert,
        is_read=False
    ).update(is_read=True)

    if request.method == "POST":
        content = request.POST.get("content", "").strip()
        # The hidden field is always submitted. An empty value explicitly
        # means the buyer selected the base listing, not the query-string variant.
        if "variant_id" in request.POST:
            post_variant_id = request.POST.get("variant_id", "").strip()
            post_variant = None
            if post_variant_id:
                try:
                    post_variant = AdvertVariant.objects.get(id=post_variant_id, advert=advert)
                except (AdvertVariant.DoesNotExist, ValueError, TypeError):
                    return redirect(reverse("conversation", kwargs={"user_id": other_user.id, "advert_id": advert.id}))
        else:
            # Backwards compatibility for older clients without the hidden field.
            post_variant = selected_variant
        message_price = post_variant.price if post_variant else advert.price
        if content:
            msg_obj = Message.objects.create(
                sender=request.user,
                receiver=other_user,
                content=content,
                advert=advert,
                variant=post_variant
            )
            # Send email notification to receiver
            from JUKA.email import send_mail
            from django.conf import settings as dj_settings
            try:
                subject = f'New message on JUKA – {advert.title}'
                body = (
                    f'Hi {other_user.first_name or other_user.username},\n\n'
                    f'{request.user.first_name or request.user.username} sent you a message about '
                    f'"{advert.title}" (KSh {message_price}):\n\n'
                    f'"{content}"\n\n'
                    f'Reply at: https://juka.co.ke/messages/conversation/{request.user.id}/{advert.id}/' + (f'?variant={post_variant.id}' if post_variant else '') + '\n\n'
                    'The JUKA Team'
                )
                send_mail(subject, body, dj_settings.DEFAULT_FROM_EMAIL, [other_user.email], fail_silently=False)
            except Exception:
                logger.exception("Failed to send new-message email to user_id=%s", other_user.pk)
        conversation_url = reverse("conversation", kwargs={"user_id": other_user.id, "advert_id": advert.id})
        if post_variant:
            conversation_url = f"{conversation_url}?variant={post_variant.id}"
        return redirect(conversation_url)

    return render(request, "conversation.html", {
        "other_user": other_user,
        "messages": messages,
        "advert": advert,
        "selected_variant": selected_variant,
        "display_image": display_image,
        "display_price": display_price,
        "variant_label": variant_label,
        "self_chat": False,
    })


@login_required
def notifications(request):
    notifs = Notification.objects.filter(
        models.Q(user=request.user) | models.Q(user__isnull=True)
    ).order_by("-timestamp")
    return render(request, "notifications.html", {"notifications": notifs})


@login_required
def mark_notification_read(request, notif_id):
    notif = get_object_or_404(Notification, id=notif_id)
    if notif.user and notif.user != request.user:
        return redirect("notifications")
    if not notif.is_read:
        notif.is_read = True
        notif.save()
    link = notif.get_link()
    if link:
        return redirect(link)
    return redirect("notification_detail", notif_id=notif.id)


@login_required
def notification_detail(request, notif_id):
    notif = get_object_or_404(Notification, id=notif_id)
    if notif.user and notif.user != request.user:
        return redirect("notifications")
    return render(request, "notification_detail.html", {"notif": notif})


def get_unread_counts(request):
    """
    Returns unread/unseen counts as JSON.
    Safe for anonymous users — returns all-zero counts instead of a redirect.
    Also used by the navbar polling script (runs every 10 s).
    """
    if not request.user.is_authenticated:
        return JsonResponse({
            "unread_messages": 0,
            "unread_notifications": 0,
            "actionable_orders": 0,
        })
    from orders.models import Order
    unread_messages = Message.objects.filter(receiver=request.user, is_read=False).count()
    unread_notifications = Notification.objects.filter(user=request.user, is_read=False).count()
    actionable_orders = (
        Order.objects.filter(
            buyer=request.user, status='pending', buyer_seen_at__isnull=True,
        ).count()
        + Order.objects.filter(
            buyer=request.user,
            status='in_progress',
            escrow__seller_fulfilled_at__isnull=False,
            buyer_seen_at__isnull=True,
        ).count()
        + Order.objects.filter(
            seller=request.user,
            status__in=['accepted', 'in_progress'],
            seller_seen_at__isnull=True,
        ).count()
    )
    return JsonResponse({
        "unread_messages": unread_messages,
        "unread_notifications": unread_notifications,
        "actionable_orders": actionable_orders,
    })
