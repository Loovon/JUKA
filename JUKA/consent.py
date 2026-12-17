"""Consent helpers for optional analytics and personalization."""
import json


def analytics_consent_granted(request):
    """Return True only when the visitor explicitly enabled analytics cookies."""
    try:
        consent = json.loads(request.COOKIES.get("juka_cc", "{}"))
    except (TypeError, ValueError):
        return False
    return isinstance(consent, dict) and consent.get("e") == 1 and consent.get("a") == 1
