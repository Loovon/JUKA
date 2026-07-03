"""
Rename all advert media files to neutral names (img_<id>_<n>.jpg)
so ad-blockers stop blocking them.

Run once: python manage.py rename_media
"""
import os
import shutil
from django.core.management.base import BaseCommand
from django.conf import settings


class Command(BaseCommand):
    help = 'Rename advert images to ad-blocker-safe neutral names'

    def handle(self, *args, **options):
        from sellers.models import Advert, AdvertImage, AdvertVariant, VariantImage

        renamed = 0
        errors = 0

        def safe_rename(old_rel, new_rel):
            """Rename file on disk, return new relative path or None on failure."""
            nonlocal renamed, errors
            old_abs = os.path.join(settings.MEDIA_ROOT, old_rel)
            new_abs = os.path.join(settings.MEDIA_ROOT, new_rel)
            if not os.path.exists(old_abs):
                return None
            os.makedirs(os.path.dirname(new_abs), exist_ok=True)
            try:
                shutil.move(old_abs, new_abs)
                renamed += 1
                return new_rel
            except Exception as e:
                self.stderr.write(f'Error renaming {old_rel}: {e}')
                errors += 1
                return None

        # ── Advert main images ────────────────────────────────────────────────
        for advert in Advert.objects.exclude(image=''):
            old = advert.image.name
            # Already renamed
            if old.startswith('p/'):
                continue
            ext = os.path.splitext(old)[1].lower() or '.jpg'
            new_rel = f'p/a/{advert.id}{ext}'
            result = safe_rename(old, new_rel)
            if result:
                advert.image.name = result
                Advert.objects.filter(pk=advert.pk).update(image=result)

        # ── Advert gallery images ─────────────────────────────────────────────
        for i, img in enumerate(AdvertImage.objects.all()):
            old = img.image.name
            if old.startswith('p/'):
                continue
            ext = os.path.splitext(old)[1].lower() or '.jpg'
            new_rel = f'p/g/{img.advert_id}_{img.id}{ext}'
            result = safe_rename(old, new_rel)
            if result:
                AdvertImage.objects.filter(pk=img.pk).update(image=result)

        # ── Variant main images ───────────────────────────────────────────────
        for v in AdvertVariant.objects.exclude(image=''):
            old = v.image.name
            if old.startswith('p/'):
                continue
            ext = os.path.splitext(old)[1].lower() or '.jpg'
            new_rel = f'p/v/{v.id}{ext}'
            result = safe_rename(old, new_rel)
            if result:
                AdvertVariant.objects.filter(pk=v.pk).update(image=result)

        # ── Variant gallery images ────────────────────────────────────────────
        for vi in VariantImage.objects.all():
            old = vi.image.name
            if old.startswith('p/'):
                continue
            ext = os.path.splitext(old)[1].lower() or '.jpg'
            new_rel = f'p/vg/{vi.variant_id}_{vi.id}{ext}'
            result = safe_rename(old, new_rel)
            if result:
                VariantImage.objects.filter(pk=vi.pk).update(image=result)

        self.stdout.write(self.style.SUCCESS(
            f'Done. Renamed: {renamed}  Errors: {errors}'
        ))
