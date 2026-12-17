"""Send personalized weekly listings only to confirmed, active marketing subscribers."""
from django.core.management.base import BaseCommand
from django.core import signing
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from django.conf import settings

from customers.models import MarketingSubscription, SavedItem
from JUKA.email import send_mail

User = get_user_model()


class Command(BaseCommand):
    help = "Send the weekly personalized listing digest to opted-in subscribers"

    def handle(self, *args, **options):
        one_week_ago = timezone.now() - timedelta(days=7)
        sent = failed = skipped = 0
        subscriptions = MarketingSubscription.objects.filter(
            is_active=True, is_confirmed=True
        ).select_related("user")
        for subscription in subscriptions.iterator():
            user = subscription.user or User.objects.filter(email__iexact=subscription.email).first()
            if not user or not user.is_active:
                skipped += 1
                continue
            category_ids = SavedItem.objects.filter(user=user).values_list(
                "advert__subcategory_id", flat=True
            ).distinct()
            if not category_ids:
                skipped += 1
                continue
            from sellers.models import Advert
            adverts = list(Advert.objects.filter(
                active=True, subcategory_id__in=category_ids,
                created_at__gte=one_week_ago,
            ).select_related("shop").order_by("-created_at")[:8])
            if not adverts:
                skipped += 1
                continue
            lines = [
                f"Hi {user.first_name or user.username}", "",
                "Here are new listings in categories you've saved on JUKA this week:", "",
            ]
            for advert in adverts:
                lines.extend([
                    f"- {advert.title} — KSh {advert.price}",
                    f"  {advert.shop.shop_name} | https://juka.co.ke{advert.get_absolute_url()}", "",
                ])
            token = signing.TimestampSigner(salt="juka-marketing-unsubscribe").sign(subscription.email)
            unsubscribe_url = "https://juka.co.ke" + reverse("marketing_unsubscribe", kwargs={"token": token})
            lines.extend([
                "Explore more at https://juka.co.ke", "",
                f"Unsubscribe from marketing emails: {unsubscribe_url}", "",
                "The JUKA Team",
            ])
            try:
                send_mail(
                    "This Week on JUKA — New Listings for You",
                    "\\n".join(lines), settings.DEFAULT_FROM_EMAIL,
                    [subscription.email], fail_silently=False,
                )
                sent += 1
            except Exception as exc:
                self.stderr.write(f"Could not send to {subscription.email}: {exc}")
                failed += 1
        self.stdout.write(self.style.SUCCESS(
            f"Digest sent: {sent}; failed: {failed}; skipped: {skipped}"
        ))
