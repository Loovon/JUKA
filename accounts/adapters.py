"""
Custom allauth adapter.

Goals:
1. New Google users get a username auto-generated from their email/name so
   they are never stuck on the intermediate /accounts/3rdparty/signup/ form.
2. An existing JUKA account whose email matches a verified Google email is
   connected automatically (Google emails are verified, so this is safe).
3. Password login is completely untouched.
"""
import re

from allauth.account.utils import user_field
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib.auth import get_user_model

User = get_user_model()


def _generate_username(email: str, display_name: str) -> str:
    """
    Derive a clean, unique username:
    1. Try the local part of the email (before @), stripped of non-word chars.
    2. Append a numeric suffix (_2, _3 …) if it clashes with an existing user.
    """
    base = re.sub(r'[^\w]', '', (email.split('@')[0] or display_name or 'user').lower())
    base = base[:28] or 'user'          # keep it short; clamp to 28 chars
    candidate = base
    n = 2
    while User.objects.filter(username=candidate).exists():
        candidate = f'{base}_{n}'
        n += 1
    return candidate


class JukaSocialAccountAdapter(DefaultSocialAccountAdapter):
    """
    Called by allauth when a social login completes for the first time.

    Overrides `populate_user` to ensure `username` is always filled in so
    SOCIALACCOUNT_AUTO_SIGNUP can complete without showing an intermediate form.
    """

    def populate_user(self, request, sociallogin, data):
        """Fill in any fields allauth could not get from the provider."""
        user = super().populate_user(request, sociallogin, data)
        # If allauth left username blank, generate one now
        if not user.username:
            email = data.get('email') or ''
            name  = data.get('name') or ''
            user_field(user, 'username', _generate_username(email, name))
        return user

    def is_auto_signup_allowed(self, request, sociallogin):
        """
        Always allow auto-signup for social logins.
        The username is now always populated by populate_user above, so the
        intermediate form is never needed.
        """
        return True

    def pre_social_login(self, request, sociallogin):
        """
        If the incoming Google email matches an existing JUKA account that
        has no social connection yet, connect the Google account to it
        automatically.  Google's own email-verification guarantees safety.
        """
        if sociallogin.is_existing:
            return                          # already connected — nothing to do
        email = (
            sociallogin.account.extra_data.get('email')
            or (sociallogin.email_addresses[0].email if sociallogin.email_addresses else None)
        )
        if not email:
            return
        try:
            existing_user = User.objects.get(email__iexact=email)
        except (User.DoesNotExist, User.MultipleObjectsReturned):
            return
        # Connect the Google account to the existing user and continue login
        sociallogin.connect(request, existing_user)
