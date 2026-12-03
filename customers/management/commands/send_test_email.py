from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.mail import send_mail


class Command(BaseCommand):
    help = "Send a one-off test email through the configured Django email backend."

    def add_arguments(self, parser):
        parser.add_argument("recipient", help="Email address to receive the test message.")

    def handle(self, *args, **options):
        recipient = options["recipient"].strip()
        if not recipient or "@" not in recipient:
            raise CommandError("Provide a valid recipient email address.")

        self.stdout.write(f"Backend: {settings.EMAIL_BACKEND}")
        self.stdout.write(f"From: {settings.DEFAULT_FROM_EMAIL}")
        self.stdout.write(f"Recipient: {recipient}")

        try:
            sent = send_mail(
                subject="JUKA transactional email test",
                message=(
                    "Hello,\n\n"
                    "This is a test message confirming that JUKA's Django email "
                    "backend can send transactional email.\n\n"
                    "The JUKA Team"
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient],
                fail_silently=False,
            )
        except Exception as exc:
            raise CommandError(f"Email delivery failed: {exc}") from exc

        if sent != 1:
            raise CommandError("The email backend did not confirm a successful send.")

        self.stdout.write(self.style.SUCCESS("Test email accepted by the configured email provider."))
