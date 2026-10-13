"""
Vercel serverless entry point for the JUKA Django application.

On cold start this module:
  1. Runs pending database migrations (idempotent — safe to run on every cold start).
  2. Collects static files into staticfiles/ so WhiteNoise can serve them.
  3. Exposes the Django WSGI application as `app` for Vercel to route requests to.

Vercel re-uses warm instances, so the setup block runs only once per container
lifetime, not on every request.
"""
import os
import sys

# Ensure the project root is on the Python path so Django can find JUKA/settings.py
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'JUKA.settings')

import django
django.setup()

# ── Run migrations on cold start ──────────────────────────────────────────────
# This is safe to call on every cold start: Django checks django_migrations and
# only applies unapplied migrations. If nothing is pending it returns immediately.
try:
    from django.core.management import call_command
    call_command('migrate', '--noinput', verbosity=0)
except Exception as e:
    # Log but do not crash — a migration failure should surface in logs, not
    # prevent the app from starting for requests that don't need the new schema.
    import logging
    logging.getLogger(__name__).error('migrate failed on cold start: %s', e)

# ── Collect static files ───────────────────────────────────────────────────────
try:
    from django.core.management import call_command as _cc
    _cc('collectstatic', '--noinput', verbosity=0)
except Exception:
    pass  # Non-fatal: WhiteNoise will serve whatever is already in staticfiles/

# ── WSGI application ──────────────────────────────────────────────────────────
from django.core.wsgi import get_wsgi_application
app = get_wsgi_application()
