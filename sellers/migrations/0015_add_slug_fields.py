from django.db import migrations, models
from django.utils.text import slugify


def generate_unique_slug(instance, base, model, slug_field):
    slug = base
    counter = 1
    lookup = {slug_field: slug}
    while model.objects.filter(**lookup).exists():
        slug = f"{base}-{counter}"
        counter += 1
        lookup = {slug_field: slug}
    return slug


def populate_slugs(apps, schema_editor):
    Shop = apps.get_model('sellers', 'Shop')
    Advert = apps.get_model('sellers', 'Advert')

    for shop in Shop.objects.all():
        if not shop.slug:
            base_slug = slugify(shop.shop_name) or 'shop'
            shop.slug = generate_unique_slug(shop, base_slug, Shop, 'slug')
            shop.save(update_fields=['slug'])

    for advert in Advert.objects.all():
        if not advert.slug:
            base_slug = slugify(advert.title) or 'product'
            advert.slug = generate_unique_slug(advert, base_slug, Advert, 'slug')
            advert.save(update_fields=['slug'])


class Migration(migrations.Migration):

    dependencies = [
        ('sellers', '0014_variant_gallery'),
    ]

    operations = [
        migrations.AddField(
            model_name='shop',
            name='slug',
            field=models.SlugField(blank=True, max_length=120, null=True),
        ),
        migrations.AddField(
            model_name='advert',
            name='slug',
            field=models.SlugField(blank=True, max_length=255, null=True),
        ),
        migrations.RunPython(populate_slugs, reverse_code=migrations.RunPython.noop),
        migrations.AlterField(
            model_name='shop',
            name='slug',
            field=models.SlugField(blank=True, max_length=120, unique=True),
        ),
        migrations.AlterField(
            model_name='advert',
            name='slug',
            field=models.SlugField(blank=True, max_length=255, unique=True),
        ),
    ]
