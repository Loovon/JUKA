"""
Weekly email digest — sends personalised listing recommendations to users.

Run manually:  python manage.py send_weekly_digest
Schedule:      Add to cron / Windows Task Scheduler to run every Monday morning.

Windows Task Scheduler example:
  Program: D:\New folder\JUKA\venv\Scripts\python.exe
  Arguments: D:\New folder\JUKA\manage.py send_weekly_digest
  Trigger: Weekly, Monday 08:00
"""
from django.core.management.base import BaseCommand
from django.core.mail import send_mass_mail
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta

User = get_user_model()


class Command(BaseCommand):
    help = 'Send weekly listing digest emails to all users with saved items'

    def handle(self, *args, **options):
        from customers.models import SavedItem
        from sellers.models import Advert

        one_week_ago = timezone.now() - timedelta(days=7)
        sent = 0
        failed = 0

        users = User.objects.filter(is_active=True).exclude(email='')

        messages = []
        for user in users:
            # Get categories the user has saved
            saved_cat_ids = (
                SavedItem.objects.filter(user=user)
                .values_list('advert__subcategory_id', flat=True)
                .distinct()
            )

            if not saved_cat_ids:
                continue

            # Find new adverts in those categories from the last week
            new_adverts = (
                Advert.objects.filter(
                    active=True,
                    subcategory_id__in=saved_cat_ids,
                    created_at__gte=one_week_ago,
                )
                .select_related('shop')
                .order_by('-created_at')[:8]
            )

            if not new_adverts:
                continue

            # Build email
            lines = [
                f"Hi {user.first_name or user.username},",
                "",
                "Here are new listings in your favourite categories on JUKA this week:",
                "",
            ]
            for advert in new_adverts:
                lines.append(f"• {advert.title} — KSh {advert.price}")
                lines.append(f"  {advert.shop.shop_name} | https://juka.co.ke{advert.get_absolute_url()}")
                lines.append("")

            lines += [
                "Visit JUKA to see all new listings:",
                "https://juka.co.ke",
                "",
                "To stop receiving these emails, update your notification preferences in your profile.",
                "",
                "The JUKA Team",
            ]

            messages.append((
                "This Week on JUKA — New Listings for You",
                "\n".join(lines),
                "noreply@juka.co.ke",
                [user.email],
            ))

        if messages:
            try:
                send_mass_mail(messages, fail_silently=False)
                sent = len(messages)
            except Exception as e:
                self.stderr.write(f"Email send error: {e}")
                failed = len(messages)

        self.stdout.write(
            self.style.SUCCESS(f"Digest sent to {sent} users. Failed: {failed}")
        )
