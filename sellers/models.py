# sellers/models.py
from django.db import models
from django.conf import settings
from django.urls import reverse
from django.utils.text import slugify
from categories.models import Category


class SellerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    store_name = models.CharField(max_length=100)
    store_description = models.TextField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    verified = models.BooleanField(default=False)

    def __str__(self):
        return f"Seller: {self.store_name}"


class Shop(models.Model):
    seller = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='shop'
    )
    shop_name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True, null=True)
    # optional later for Google Maps
    location = models.CharField(max_length=255, blank=True, null=True)  # e.g., "Nairobi, Kenya"
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    # Media
    logo = models.ImageField(upload_to="shops/logos/", blank=True, null=True)
    banner = models.ImageField(upload_to="shops/banners/", blank=True, null=True)
    # Contact & Location
    email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=20, blank=True, null=True)
    address = models.CharField(max_length=255, blank=True, null=True)
    delivery_areas = models.TextField(blank=True, null=True, help_text="List of areas served (comma separated)")
    # Payment
    payment_number = models.CharField(max_length=50, blank=True, null=True, help_text="Mpesa / Mobile Money")
    bank_account = models.CharField(max_length=100, blank=True, null=True)

    # Policies
    refund_policy = models.TextField(blank=True, null=True)
    delivery_policy = models.TextField(blank=True, null=True)

    # Preferences
    active = models.BooleanField(default=True)
    notify_on_order = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    rank = models.CharField(
        max_length=20,
        choices=[("hustler", "Hustler"), ("verified", "Verified"), ("pro", "Pro")],
        default="hustler"
    )
    avg_response_hours = models.FloatField(null=True, blank=True, help_text="Average seller response time in hours")

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.shop_name) or 'shop'
            slug = base_slug
            counter = 1
            while Shop.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.shop_name

    def get_absolute_url(self):
        return reverse('public_shop', kwargs={'shop_slug': self.slug})


class Advert(models.Model):
    shop = models.ForeignKey(
        Shop,
        related_name='adverts',
        on_delete=models.CASCADE
    )
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    parent_category = models.ForeignKey(Category, null=True, blank=True, related_name='parent_ads', on_delete=models.CASCADE)
    subcategory = models.ForeignKey(Category, null=True, blank=True, related_name='sub_ads', on_delete=models.CASCADE)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    type = models.CharField(max_length=50, blank=True, null=True)
    size = models.CharField(max_length=50, blank=True, null=True)
    thickness = models.CharField(max_length=20, blank=True, null=True)
    color = models.CharField(max_length=50, blank=True, null=True)
    weight = models.CharField(max_length=50, blank=True, null=True)  # <-- new
    shape = models.CharField(max_length=50, blank=True, null=True)
    image = models.ImageField(upload_to="adverts/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # new fields
    attributes = models.TextField(blank=True, null=True)  # freeform attributes
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    active = models.BooleanField(default=True)  # Active or Draft

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title) or 'product'
            slug = base_slug
            counter = 1
            while Advert.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        # Canonical URL: slug-only, no numeric ID exposed
        return reverse('product_detail_with_slug', kwargs={'advert_slug': self.slug})

    def __str__(self):
        return self.title

class AdvertVariant(models.Model):
    advert = models.ForeignKey(Advert, related_name="variants", on_delete=models.CASCADE)
    size = models.CharField(max_length=50, blank=True, null=True)
    color = models.CharField(max_length=50, blank=True, null=True)
    type = models.CharField(max_length=50, blank=True, null=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    image = models.ImageField(upload_to="variants/", blank=True, null=True)
    stock = models.IntegerField(default=0)

    def __str__(self):
        return f"Variant of {self.advert.title} ({self.size or ''} {self.color or ''})"


class VariantImage(models.Model):
    variant = models.ForeignKey(AdvertVariant, related_name="images", on_delete=models.CASCADE)
    image = models.ImageField(upload_to="variant_gallery/")

    def __str__(self):
        return f"Image for variant {self.variant.id}"


class AdvertImage(models.Model):
    advert = models.ForeignKey(Advert, related_name="images", on_delete=models.CASCADE)
    image = models.ImageField(upload_to="advert_gallery/")
    alt_text = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"{self.advert.title} gallery image"


class ShopImage(models.Model):
    shop = models.ForeignKey("Shop", related_name="images", on_delete=models.CASCADE)
    image = models.ImageField(upload_to="shops/")

    def __str__(self):
        return f"Image for {self.shop.shop_name}"


class SellerVerification(models.Model):
    """
    Seller trust system with verification levels:
    - basic: email and phone verified
    - verified: national ID and selfie verified
    - trusted: business registration verified
    """
    VERIFICATION_STATUS_CHOICES = (
        ('none', 'Not Verified'),
        ('basic', 'Basic'),
        ('verified', 'Verified'),
        ('trusted', 'Trusted'),
    )
    
    seller = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='verification')
    status = models.CharField(max_length=20, choices=VERIFICATION_STATUS_CHOICES, default='none')
    email_verified = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False)
    id_verified = models.BooleanField(default=False)
    selfie_verified = models.BooleanField(default=False)
    business_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.seller.username} - {self.status}"


class VerificationDocument(models.Model):
    """Store verification documents with audit trail"""
    DOC_TYPE_CHOICES = (
        ('national_id', 'National ID'),
        ('selfie', 'Selfie'),
        ('business_reg', 'Business Registration'),
    )
    
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='verification_docs')
    doc_type = models.CharField(max_length=20, choices=DOC_TYPE_CHOICES)
    document = models.FileField(upload_to='verification_docs/')
    status = models.CharField(max_length=20, choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected')], default='pending')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_verifications')
    rejection_reason = models.TextField(blank=True)

    def __str__(self):
        return f"{self.seller.username} - {self.doc_type}"


class ScamReport(models.Model):
    """Report scams, suspicious sellers, or listings"""
    REPORT_TYPE_CHOICES = (
        ('seller', 'Report Seller'),
        ('listing', 'Report Listing'),
        ('conversation', 'Report Conversation'),
    )
    
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='scam_reports')
    report_type = models.CharField(max_length=20, choices=REPORT_TYPE_CHOICES)
    subject = models.CharField(max_length=255)
    description = models.TextField()
    reported_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reports_against')
    reported_advert = models.ForeignKey(Advert, on_delete=models.SET_NULL, null=True, blank=True, related_name='scam_reports')
    status = models.CharField(max_length=20, choices=[('submitted', 'Submitted'), ('reviewing', 'Reviewing'), ('resolved', 'Resolved'), ('dismissed', 'Dismissed')], default='submitted')
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.report_type}: {self.subject}"


class AuditLog(models.Model):
    """Audit trail for user actions"""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='audit_logs')
    action = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['user', '-timestamp']),
        ]

    def __str__(self):
        return f"{self.user} - {self.action} at {self.timestamp}"


class SellerSubscription(models.Model):
    PLAN_CHOICES = [
        ('hustler', 'Hustler – KSh 500/mo'),
        ('verified', 'Verified – KSh 2,500/mo'),
        ('pro', 'Pro – KSh 5,000/mo'),
    ]
    BADGE_MAP = {'hustler': 'hustler', 'verified': 'verified', 'pro': 'pro'}

    seller = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='subscription')
    plan = models.CharField(max_length=20, choices=PLAN_CHOICES, default='hustler')
    is_active = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    mpesa_reference = models.CharField(max_length=100, blank=True)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.seller.username} – {self.plan}"

    @property
    def badge(self):
        return self.BADGE_MAP.get(self.plan, 'hustler')

    @property
    def plan_amount(self):
        return {'hustler': 500, 'verified': 2500, 'pro': 5000}.get(self.plan, 500)


class SellerReview(models.Model):
    """Buyer reviews/trust scores for sellers - positive and negative"""
    SENTIMENT_CHOICES = [
        ('positive', 'Positive'),
        ('negative', 'Negative'),
        ('neutral', 'Neutral'),
    ]
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='seller_reviews')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='given_seller_reviews')
    sentiment = models.CharField(max_length=10, choices=SENTIMENT_CHOICES, default='positive')
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('seller', 'reviewer')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.reviewer.username} → {self.seller.username}: {self.sentiment}"
