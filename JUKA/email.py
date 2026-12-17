"""JUKA email helpers.

All application-generated messages use the verified Resend sender and direct
customer replies to the human-operated Zoho support inbox.
"""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives


def send_mail(subject, message, from_email, recipient_list, fail_silently=False,
              auth_user=None, auth_password=None, connection=None,
              html_message=None):
    """Drop-in send_mail wrapper that consistently sets JUKA's Reply-To."""
    reply_to = getattr(settings, "JUKA_REPLY_TO_EMAIL", "").strip()
    email = EmailMultiAlternatives(
        subject=subject,
        body=message,
        from_email=from_email or settings.DEFAULT_FROM_EMAIL,
        to=recipient_list,
        connection=connection,
        auth_user=auth_user,
        auth_password=auth_password,
        reply_to=[reply_to] if reply_to else None,
    )
    if html_message:
        email.attach_alternative(html_message, "text/html")
    return email.send(fail_silently=fail_silently)
