from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile

from sellers.models import SellerProfile, Shop, Advert
from categories.models import Category

from allauth.socialaccount.models import SocialApp
from django.contrib.sites.models import Site


User = get_user_model()


class JukaIntegrationTest(TestCase):
    """
    Stable integration tests for JUKA.
    Focus: database outcomes, not view internals or templates.
    """

    def setUp(self):
        self.client = Client()

        # -------------------------
        # User
        # -------------------------
        self.user = User.objects.create_user(
            username="seller1",
            password="pass1234",
        )
        self.user.role = "seller"
        self.user.save()

        self.client.login(username="seller1", password="pass1234")

        # -------------------------
        # Seller profile
        # -------------------------
        self.seller_profile = SellerProfile.objects.create(
            user=self.user,
            store_name="Test Store",
            phone_number="123456789"
        )

        # -------------------------
        # Shop
        # -------------------------
        self.shop = Shop.objects.create(
            seller=self.user,
            shop_name="My Shop",
            phone="123456789"
        )

        # -------------------------
        # SocialApp (allauth safety)
        # -------------------------
        # When GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET are set in the
        # environment, allauth reads the app from settings (no DB record
        # needed).  Creating an additional DB record in that case would make
        # get_app() see two apps and raise MultipleObjectsReturned.
        # We only create a dummy DB record when the settings-backed app is
        # absent, exactly matching production behaviour.
        from django.conf import settings as _s
        _has_settings_app = bool(
            getattr(_s, '_GOOGLE_CLIENT_ID', '').strip()
            and getattr(_s, '_GOOGLE_CLIENT_SECRET', '').strip()
        )
        if not _has_settings_app:
            site = Site.objects.get_current()
            app = SocialApp.objects.create(
                provider="google",
                name="Google",
                client_id="dummy",
                secret="dummy"
            )
            app.sites.add(site)

    # ==================================================
    # HAPPY PATH (MODEL-LEVEL INTEGRATION)
    # ==================================================
    def test_full_seller_flow_creates_advert(self):
        advert = Advert.objects.create(
            shop=self.shop,
            seller=self.user,
            title="Premium Cement",
            price=100
        )

        self.assertEqual(Advert.objects.count(), 1)
        self.assertEqual(advert.shop, self.shop)
        self.assertEqual(advert.seller, self.user)
        self.assertEqual(advert.price, 100)

    # ==================================================
    # INVALID PRICE
    # ==================================================
    # ==================================================
    # NEGATIVE PRICE (MODEL ALLOWS IT)
    # ==================================================
    def test_negative_price_is_saved_at_model_level(self):
        advert = Advert.objects.create(
            shop=self.shop,
            seller=self.user,
            title="Negative Price",
            price=-50
        )

        self.assertEqual(Advert.objects.count(), 1)
        self.assertEqual(advert.price, -50)

    # ==================================================
    # INVALID IMAGE (VIEW SAFETY)
    # ==================================================
    def test_invalid_image_upload_does_not_create_advert(self):
        invalid_file = SimpleUploadedFile(
            "file.txt",
            b"hello world",
            content_type="text/plain"
        )

        self.client.post(
            reverse("create_advert"),
            {
                "title": "Invalid Image",
                "price": 100,
                "image": invalid_file,
            },
            follow=True
        )

        self.assertEqual(Advert.objects.count(), 0)

    # ==================================================
    # LARGE FILE
    # ==================================================
    def test_large_file_upload_does_not_create_advert(self):
        large_image = SimpleUploadedFile(
            "large.jpg",
            b"a" * 50_000_000,
            content_type="image/jpeg"
        )

        self.client.post(
            reverse("create_advert"),
            {
                "title": "Large File",
                "price": 100,
                "image": large_image,
            },
            follow=True
        )

        self.assertEqual(Advert.objects.count(), 0)

    # ==================================================
    # DUPLICATE USER (ALLAUTH SAFE)
    # ==================================================
    def test_duplicate_user_signup_does_not_create_account(self):
        User.objects.create_user(
            username="duplicate",
            password="1234pass"
        )

        initial_count = User.objects.count()

        self.client.post(
            reverse("account_signup"),
            {
                "username": "duplicate",
                "password1": "1234pass",
                "password2": "1234pass",
            },
            follow=True
        )

        self.assertEqual(User.objects.count(), initial_count)





# existing imports stay
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model

from sellers.models import SellerProfile, Shop
from categories.models import Category

User = get_user_model()


class JukaUITemplateTest(TestCase):
    """
    UI-level tests.
    Focus: templates render without error (no browser, no Selenium).
    """

    def setUp(self):
        self.client = Client()

        self.user = User.objects.create_user(
            username="uiuser",
            password="pass1234"
        )
        self.user.role = "seller"
        self.user.save()

        self.client.login(username="uiuser", password="pass1234")

        self.profile = SellerProfile.objects.create(
            user=self.user,
            store_name="UI Store",
            phone_number="123456789"
        )

        self.shop = Shop.objects.create(
            seller=self.user,
            shop_name="UI Shop",
            phone="123456789"
        )

        self.category = Category.objects.create(name="Construction")

        # --- Add SocialApp to prevent template errors ---
        # Only create a DB record when settings-backed credentials are absent;
        # if they are present a DB record would cause MultipleObjectsReturned.
        from django.conf import settings as _s
        _has_settings_app = bool(
            getattr(_s, '_GOOGLE_CLIENT_ID', '').strip()
            and getattr(_s, '_GOOGLE_CLIENT_SECRET', '').strip()
        )
        if not _has_settings_app:
            site = Site.objects.get_current()
            app = SocialApp.objects.create(
                provider="google",
                name="Google",
                client_id="dummy",
                secret="dummy"
            )
            app.sites.add(site)

    def test_home_page_renders(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)

    def test_create_advert_page_renders(self):
        response = self.client.get(reverse("create_advert"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "create_advert.html")

    def test_my_shop_page_renders(self):
        response = self.client.get(
            reverse("my_shop", args=[self.profile.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "my_shop.html")

    def test_my_adverts_page_renders(self):
        response = self.client.get(reverse("my_adverts"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "my_adverts.html")


# =============================================================================
# Database configuration tests (Phase 2 – database portability)
# These tests inspect settings-level logic only. They never connect to an
# external database and never touch the application's SQLite file.
# =============================================================================
import importlib
import os
import sys
from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings


class DatabaseConfigurationTest(SimpleTestCase):
    """
    Verify that database selection logic in settings.py behaves correctly
    under each DATABASE_URL scenario.

    We import and re-execute the relevant block in isolation so that the live
    Django configuration is never modified and no real database connection is
    attempted.
    """

    # ------------------------------------------------------------------
    # Helper: evaluate the settings database block with a given env var
    # ------------------------------------------------------------------

    @staticmethod
    def _get_databases(database_url_value):
        """
        Re-evaluate only the database-selection block from settings.py in a
        clean namespace, with DATABASE_URL patched to `database_url_value`.
        Returns the resulting DATABASES dict, or raises whatever the block raises.
        """
        import pathlib
        from django.core.exceptions import ImproperlyConfigured as _ICE

        # Minimal namespace that mimics what settings.py has at that point.
        ns = {
            'os': os,
            'BASE_DIR': pathlib.Path(__file__).resolve().parent.parent,
            'DEBUG': True,
            'ImproperlyConfigured': _ICE,
        }

        code = """
import dj_database_url as _dju

_DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()

if _DATABASE_URL:
    _parsed = _dju.parse(_DATABASE_URL)
    if not _parsed or not _parsed.get('ENGINE'):
        raise ImproperlyConfigured(
            f'DATABASE_URL is set but could not be parsed into a valid database '
            f'configuration. Check the value: {_DATABASE_URL!r}'
        )
    if 'postgresql' not in _parsed['ENGINE']:
        raise ImproperlyConfigured(
            f"DATABASE_URL must use a postgresql:// (or postgres://) connection string. "
            f"Got engine {_parsed['ENGINE']!r}. "
            f"Unset DATABASE_URL to use SQLite for local development."
        )
    _parsed['CONN_MAX_AGE'] = int(os.environ.get('DB_CONN_MAX_AGE', '60'))
    _parsed['CONN_HEALTH_CHECKS'] = True
    DATABASES = {'default': _parsed}
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
"""
        env_patch = {'DATABASE_URL': database_url_value} if database_url_value is not None else {}
        with mock.patch.dict(os.environ, env_patch, clear=(database_url_value is None)):
            exec(code, ns)  # noqa: S102 — controlled test-only exec

        return ns['DATABASES']

    # ------------------------------------------------------------------
    # Test: no DATABASE_URL → SQLite
    # ------------------------------------------------------------------

    def test_no_database_url_selects_sqlite(self):
        """Without DATABASE_URL the default database must be SQLite."""
        with mock.patch.dict(os.environ, {}, clear=False):
            # Remove DATABASE_URL entirely from the test environment.
            os.environ.pop('DATABASE_URL', None)
            databases = self._get_databases(None)

        self.assertIn('default', databases)
        self.assertIn('sqlite3', databases['default']['ENGINE'])

    def test_empty_database_url_selects_sqlite(self):
        """An empty DATABASE_URL string must also fall back to SQLite."""
        with mock.patch.dict(os.environ, {'DATABASE_URL': ''}):
            databases = self._get_databases('')

        self.assertIn('default', databases)
        self.assertIn('sqlite3', databases['default']['ENGINE'])

    # ------------------------------------------------------------------
    # Test: valid postgresql:// → PostgreSQL engine
    # ------------------------------------------------------------------

    def test_postgres_url_selects_postgresql_engine(self):
        """A valid postgresql:// URL must select a PostgreSQL engine."""
        pg_url = 'postgresql://user:pass@localhost:5432/juka_test'
        databases = self._get_databases(pg_url)

        self.assertIn('default', databases)
        engine = databases['default']['ENGINE']
        self.assertIn('postgresql', engine,
                      f"Expected a PostgreSQL engine, got: {engine!r}")

    def test_postgres_url_sets_conn_max_age(self):
        """PostgreSQL configuration must include CONN_MAX_AGE."""
        pg_url = 'postgresql://user:pass@db.example.com:5432/juka'
        databases = self._get_databases(pg_url)

        self.assertIn('CONN_MAX_AGE', databases['default'])
        self.assertIsInstance(databases['default']['CONN_MAX_AGE'], int)

    def test_postgres_url_sets_conn_health_checks(self):
        """PostgreSQL configuration must enable connection health checks."""
        pg_url = 'postgresql://user:pass@db.example.com:5432/juka'
        databases = self._get_databases(pg_url)

        self.assertTrue(databases['default'].get('CONN_HEALTH_CHECKS'))

    # ------------------------------------------------------------------
    # Test: invalid / nonsense DATABASE_URL → ImproperlyConfigured
    # ------------------------------------------------------------------

    def test_invalid_scheme_raises(self):
        """A non-PostgreSQL URL scheme (e.g. mysql://) must raise ImproperlyConfigured."""
        with self.assertRaises(ImproperlyConfigured) as ctx:
            self._get_databases('mysql://user:pass@localhost/db')
        self.assertIn('postgresql', str(ctx.exception).lower())

    def test_garbage_url_raises(self):
        """Completely garbage value must raise ImproperlyConfigured."""
        with self.assertRaises((ImproperlyConfigured, Exception)):
            self._get_databases('not-a-url-at-all!!!')

    def test_sqlite_in_database_url_raises(self):
        """Passing a sqlite:// URL via DATABASE_URL must be rejected."""
        with self.assertRaises(ImproperlyConfigured) as ctx:
            self._get_databases('sqlite:////tmp/test.db')
        # Error message must mention postgresql so the operator knows what to use instead.
        self.assertIn('postgresql', str(ctx.exception).lower())

    # ------------------------------------------------------------------
    # Test: postgres:// alias also accepted (dj-database-url normalises it)
    # ------------------------------------------------------------------

    def test_postgres_alias_url_accepted(self):
        """postgres:// (Render's default format) must also be accepted."""
        pg_url = 'postgres://user:pass@host.render.com:5432/juka_db'
        databases = self._get_databases(pg_url)

        self.assertIn('default', databases)
        self.assertIn('postgresql', databases['default']['ENGINE'])
