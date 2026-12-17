# customers/models.py
from django.db import models
from django.conf import settings
from products.models import Product
from sellers.models import Advert
from django.db.models.signals import post_save
from django.dispatch import receiver
from accounts.models import CustomUser
from django.core.validators import MinValueValidator, MaxValueValidator



class CustomerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    phone = models.CharField(max_length=15, blank=True)
    address = models.TextField(blank=True)
    loyalty_points = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"Customer: {self.user.username}"


class CartItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    advert = models.ForeignKey("sellers.Advert", on_delete=models.CASCADE)  # switched from Product → Advert
    quantity = models.PositiveIntegerField(default=1)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'advert')  # avoid duplicate entries

    def __str__(self):
        return f"{self.user.username} - {self.advert.title} ({self.quantity})"

    def subtotal(self):
        return self.advert.price * self.quantity


class SavedItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    advert = models.ForeignKey("sellers.Advert", on_delete=models.CASCADE)
    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'advert')  # avoid duplicates

    def __str__(self):
        return f"{self.user.username} saved {self.advert.title}"


class AdvertLike(models.Model):
    """Tracks individual likes per advert (separate from saves)"""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    advert = models.ForeignKey("sellers.Advert", on_delete=models.CASCADE, related_name="likes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'advert')

    def __str__(self):
        return f"{self.user.username} likes {self.advert.title}"


@receiver(post_save, sender=CustomUser)
def create_customer_profile(sender, instance, created, **kwargs):
    if created:
        CustomerProfile.objects.get_or_create(user=instance)


class Review(models.Model):
    advert = models.ForeignKey(Advert, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True)
    image = models.ImageField(upload_to="review_images/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} review on {self.advert.title}"


class ProductView(models.Model):
    """Track which products a user has visited"""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='product_views')
    session_key = models.CharField(max_length=40, blank=True)
    advert = models.ForeignKey('sellers.Advert', on_delete=models.CASCADE, related_name='page_views')
    viewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-viewed_at']
        indexes = [models.Index(fields=['user', '-viewed_at']), models.Index(fields=['session_key', '-viewed_at'])]

    def __str__(self):
        return f"View of {self.advert.title}"


class MarketingSubscription(models.Model):
    """A separately consented, double-opt-in subscription to JUKA marketing email."""
    email = models.EmailField(unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="marketing_subscriptions",
    )
    is_confirmed = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    consent_source = models.CharField(max_length=120, blank=True, default="website")
    consent_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email} ({'active' if self.is_active and self.is_confirmed else 'not subscribed'})"
