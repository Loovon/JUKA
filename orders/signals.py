"""
Order seen-flag signals.

When an Order's status transitions to a state that needs the counterparty's
attention, their seen_at is reset to NULL so their badge reappears.

Transitions that matter:
  pending  → accepted   : payment confirmed → SELLER must act (seen_at reset)
  accepted → in_progress: seller accepted   → BUYER should know (buyer_seen_at reset)
  in_progress           : seller fulfilled  → handled in views via
                          _reset_seen_for_counterparty; no dedicated status change.
  in_progress → completed: buyer confirmed  → no badge needed (order done)
  any       → disputed  : either party      → both see the dispute

The signal compares old vs new status without reading the full object twice:
it stores the old status on the instance before save and reads it after.
"""
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver


@receiver(pre_save, sender='orders.Order')
def _capture_old_status(sender, instance, **kwargs):
    """Stash the current DB status on the instance before the save overwrites it."""
    if instance.pk:
        try:
            instance._pre_save_status = sender.objects.filter(pk=instance.pk).values_list('status', flat=True).first()
        except Exception:
            instance._pre_save_status = None
    else:
        instance._pre_save_status = None


@receiver(post_save, sender='orders.Order')
def _reset_seen_on_status_change(sender, instance, created, **kwargs):
    """
    After a status change, clear the relevant seen_at so the counterparty's
    badge reappears.  Uses a direct queryset update to avoid re-triggering signals.
    """
    old = getattr(instance, '_pre_save_status', None)
    new = instance.status

    if created or old == new:
        return  # no transition — nothing to do

    update_fields = {}

    # Payment confirmed: status → 'accepted'
    # The seller hasn't seen the paid order yet → clear seller_seen_at
    if new == 'accepted' and old != 'accepted':
        update_fields['seller_seen_at'] = None

    # Seller moved the order to in_progress (accepted it) → buyer should see it
    elif new == 'in_progress' and old == 'accepted':
        update_fields['buyer_seen_at'] = None

    # Order disputed → both parties need to act
    elif new == 'disputed':
        update_fields['buyer_seen_at']  = None
        update_fields['seller_seen_at'] = None

    if update_fields:
        sender.objects.filter(pk=instance.pk).update(**update_fields)
