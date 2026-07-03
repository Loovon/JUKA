"""
Sellers app signals:
- Auto-compress images on Advert and AdvertImage save
- Track seller response time on Message send
"""
from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender='sellers.Advert')
def compress_advert_image(sender, instance, **kwargs):
    """Compress main advert image after save."""
    if instance.image:
        try:
            from sellers.image_utils import compress_image
            compress_image(instance.image)
        except Exception:
            pass  # Never crash on image compression


@receiver(post_save, sender='sellers.AdvertImage')
def compress_gallery_image(sender, instance, **kwargs):
    """Compress gallery images after save."""
    if instance.image:
        try:
            from sellers.image_utils import compress_image
            compress_image(instance.image)
        except Exception:
            pass


@receiver(post_save, sender='messaging.Message')
def update_seller_response_time(sender, instance, created, **kwargs):
    """
    Track seller average response time.
    When a seller replies to a buyer message, calculate the response gap.
    """
    if not created:
        return
    try:
        from messaging.models import Message
        from sellers.models import Shop
        # Only track when a seller is responding (receiver is the original sender)
        # We update the shop's avg_response_hours field if it exists
        shop = Shop.objects.filter(seller=instance.sender).first()
        if not shop:
            return
        # Find the previous message in this thread from the buyer
        prev = Message.objects.filter(
            advert=instance.advert,
            sender=instance.receiver,  # buyer
            receiver=instance.sender,  # seller
        ).order_by('-timestamp').first()
        if prev:
            delta_hours = (instance.timestamp - prev.timestamp).total_seconds() / 3600
            # Exponential moving average (alpha=0.3)
            current = getattr(shop, 'avg_response_hours', None) or delta_hours
            shop.avg_response_hours = round(0.3 * delta_hours + 0.7 * current, 1)
            shop.save(update_fields=['avg_response_hours'])
    except Exception:
        pass
