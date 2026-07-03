import os
import sys
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'JUKA.settings')
django.setup()

import shutil
from sellers.models import AdvertImage, Advert
from django.conf import settings

# Fix broken AdvertImage records
broken = [x for x in AdvertImage.objects.all()
          if x.image.name and not os.path.exists(os.path.join(settings.MEDIA_ROOT, x.image.name))]
print(f'Broken gallery records: {len(broken)}')

fixed = 0
cleared = 0
for img in broken:
    old_abs = os.path.join(settings.MEDIA_ROOT, img.image.name)
    ext = os.path.splitext(img.image.name)[1].lower() or '.jpg'
    new_rel = f'p/g/{img.advert_id}_{img.id}{ext}'
    new_abs = os.path.join(settings.MEDIA_ROOT, new_rel)

    if os.path.exists(old_abs):
        os.makedirs(os.path.dirname(new_abs), exist_ok=True)
        shutil.move(old_abs, new_abs)
        AdvertImage.objects.filter(pk=img.pk).update(image=new_rel)
        fixed += 1
    else:
        # File genuinely gone — clear so template uses placeholder
        AdvertImage.objects.filter(pk=img.pk).update(image='')
        cleared += 1

print(f'Fixed: {fixed}  Cleared missing: {cleared}')

# Now fix adverts whose main image points to advert_gallery/ and is missing
broken_adverts = [a for a in Advert.objects.exclude(image='')
                  if not os.path.exists(os.path.join(settings.MEDIA_ROOT, a.image.name))]
print(f'Broken advert main images: {len(broken_adverts)}')
for a in broken_adverts:
    # Promote first gallery image if available
    first_gallery = AdvertImage.objects.filter(advert=a).exclude(image='').first()
    if first_gallery:
        Advert.objects.filter(pk=a.pk).update(image=first_gallery.image.name)
        print(f'  Promoted gallery image for advert {a.id}')
    else:
        Advert.objects.filter(pk=a.pk).update(image='')
        print(f'  Cleared advert {a.id} (no images available)')

# Final verification
still_broken = [x for x in AdvertImage.objects.exclude(image='')
                if not os.path.exists(os.path.join(settings.MEDIA_ROOT, x.image.name))]
still_broken_a = [a for a in Advert.objects.exclude(image='')
                  if not os.path.exists(os.path.join(settings.MEDIA_ROOT, a.image.name))]
print(f'\nFinal: broken gallery={len(still_broken)}  broken advert main={len(still_broken_a)}')
print('DONE')
