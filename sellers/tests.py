# sellers/tests/test_models.py
from django.test import TestCase
from django.contrib.auth import get_user_model
from sellers.models import SellerProfile, Shop

User = get_user_model()

class SellerProfileModelTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="seller1",
            password="pass123"
        )

    def test_seller_profile_created(self):
        profile = SellerProfile.objects.create(
            user=self.user,
            store_name="JUKA Store"
        )
        self.assertEqual(profile.store_name, "JUKA Store")
        self.assertFalse(profile.verified)

    def test_str_representation(self):
        profile = SellerProfile.objects.create(
            user=self.user,
            store_name="My Shop"
        )
        self.assertEqual(str(profile), "Seller: My Shop")


class ShopModelTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="seller2",
            password="pass123"
        )

    def test_shop_creation_defaults(self):
        shop = Shop.objects.create(
            seller=self.user,
            shop_name="JUKA Main Shop"
        )
        self.assertTrue(shop.active)
        self.assertEqual(shop.rank, "hustler")

    def test_one_shop_per_seller(self):
        Shop.objects.create(
            seller=self.user,
            shop_name="Shop One"
        )
        with self.assertRaises(Exception):
            Shop.objects.create(
                seller=self.user,
                shop_name="Shop Two"
            )

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from sellers.models import Shop, Advert, AdvertVariant, ShopImage
from categories.models import Category

User = get_user_model()


class AdvertModelTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="seller",
            password="pass123",
            role="seller"
        )

        self.shop = Shop.objects.create(
            seller=self.user,
            shop_name="JUKA Shop"
        )

        self.image = SimpleUploadedFile(
            name="test.jpg",
            content=b"file_content",
            content_type="image/jpeg"
        )

    def test_advert_creation(self):
        advert = Advert.objects.create(
            shop=self.shop,
            seller=self.user,
            title="Phone",
            price=10000,
            image=self.image
        )

        self.assertEqual(advert.title, "Phone")
        self.assertEqual(advert.shop, self.shop)
        self.assertTrue(advert.active)

    def test_advert_deleted_with_shop(self):
        advert = Advert.objects.create(
            shop=self.shop,
            seller=self.user,
            title="TV",
            price=50000,
            image=self.image
        )
        self.shop.delete()
        self.assertEqual(Advert.objects.count(), 0)


class AdvertVariantTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username="seller2", password="pass")
        self.shop = Shop.objects.create(seller=self.user, shop_name="FurniShop")

        self.advert = Advert.objects.create(
            shop=self.shop,
            seller=self.user,
            title="Table",
            price=2000,
            image=SimpleUploadedFile("a.jpg", b"img")
        )

    def test_variant_creation(self):
        variant = AdvertVariant.objects.create(
            advert=self.advert,
            color="Brown",
            type="Wood",
            price=2500
        )

        self.assertEqual(str(variant), "Variant of Table ( Brown)")


class ShopImageTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username="seller3", password="pass")
        self.shop = Shop.objects.create(seller=self.user, shop_name="ImageShop")

    def test_shop_image_upload(self):
        image = ShopImage.objects.create(
            shop=self.shop,
            image=SimpleUploadedFile("logo.jpg", b"img")
        )

        self.assertEqual(image.shop, self.shop)


# ---------------------------------------------------------------------------
# PayoutAccountAuditTests -- Phase 5
# ---------------------------------------------------------------------------

from decimal import Decimal
from django.test import override_settings
from sellers.models import PayoutAccountChange


class PayoutAccountAuditTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user(username="audit_seller", password="p")
        self.shop = Shop.objects.create(seller=self.seller, shop_name="Audit Shop")

    @override_settings(PAYOUT_AUDIT_HMAC_KEY="test-hmac-key", DEBUG=True)
    def test_new_shop_creates_no_audit_record(self):
        self.assertEqual(PayoutAccountChange.objects.count(), 0)

    @override_settings(PAYOUT_AUDIT_HMAC_KEY="test-hmac-key", DEBUG=True)
    def test_payment_number_change_creates_audit_record(self):
        self.shop.payment_number = "0712345678"
        self.shop.save()
        self.assertEqual(PayoutAccountChange.objects.filter(field_name="payment_number").count(), 1)

    @override_settings(PAYOUT_AUDIT_HMAC_KEY="test-hmac-key", DEBUG=True)
    def test_audit_record_does_not_store_raw_value(self):
        self.shop.payment_number = "0712345678"
        self.shop.save()
        rec = PayoutAccountChange.objects.get(field_name="payment_number")
        self.assertNotEqual(rec.new_value_hmac, "0712345678")
        self.assertNotIn("0712345678", rec.masked_new_value)

    @override_settings(PAYOUT_AUDIT_HMAC_KEY="test-hmac-key", DEBUG=True)
    def test_masked_value_shows_partial(self):
        self.shop.payment_number = "0712345678"
        self.shop.save()
        rec = PayoutAccountChange.objects.get(field_name="payment_number")
        self.assertIn("07", rec.masked_new_value)
        self.assertIn("678", rec.masked_new_value)

    @override_settings(PAYOUT_AUDIT_HMAC_KEY="test-hmac-key", DEBUG=True)
    def test_bank_account_change_creates_audit_record(self):
        self.shop.bank_account = "1234567890"
        self.shop.save()
        self.assertEqual(PayoutAccountChange.objects.filter(field_name="bank_account").count(), 1)

    @override_settings(PAYOUT_AUDIT_HMAC_KEY="test-hmac-key", DEBUG=True)
    def test_unchanged_fields_do_not_create_records(self):
        self.shop.shop_name = "Updated Name"
        self.shop.save(update_fields=["shop_name"])
        self.assertEqual(PayoutAccountChange.objects.count(), 0)

    @override_settings(PAYOUT_AUDIT_HMAC_KEY="test-hmac-key", DEBUG=True)
    def test_update_fields_with_payout_field_audits(self):
        self.shop.payment_number = "0799999999"
        self.shop.save(update_fields=["payment_number"])
        self.assertEqual(PayoutAccountChange.objects.filter(field_name="payment_number").count(), 1)
