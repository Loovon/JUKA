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


def add_slug_unique_indexes(apps, schema_editor):
    """
    Create UNIQUE indexes for slug on sellers_shop and sellers_advert using
    IF NOT EXISTS so this step is idempotent on both a fresh database and one
    where a previous failed migration attempt already created these objects.

    We use raw SQL instead of AlterField because on PostgreSQL, AlterField
    unconditionally emits a secondary varchar_pattern_ops (_like) index the
    moment it detects a uniqueness change, and there is no field option that
    suppresses it.  IF NOT EXISTS is supported on both SQLite (≥3.24) and
    PostgreSQL (≥9.5), covering all supported versions.

    The matching state_operations below keep Django's internal migration state
    consistent with what the database now contains.
    """
    vendor = schema_editor.connection.vendor

    # --- sellers_shop.slug ---
    schema_editor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS sellers_shop_slug_96ffc67a_uniq "
        "ON sellers_shop (slug)"
    )
    if vendor == 'postgresql':
        # PostgreSQL needs a varchar_pattern_ops index for correct LIKE queries
        # outside the C locale (Django would normally create this alongside the
        # unique index; we do it explicitly here so it is also idempotent).
        schema_editor.execute(
            "CREATE INDEX IF NOT EXISTS sellers_shop_slug_96ffc67a_like "
            "ON sellers_shop (slug varchar_pattern_ops)"
        )
        schema_editor.execute(
            "ALTER TABLE sellers_shop ALTER COLUMN slug SET NOT NULL"
        )

    # --- sellers_advert.slug ---
    schema_editor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS sellers_advert_slug_dd71e6d0_uniq "
        "ON sellers_advert (slug)"
    )
    if vendor == 'postgresql':
        schema_editor.execute(
            "CREATE INDEX IF NOT EXISTS sellers_advert_slug_dd71e6d0_like "
            "ON sellers_advert (slug varchar_pattern_ops)"
        )
        schema_editor.execute(
            "ALTER TABLE sellers_advert ALTER COLUMN slug SET NOT NULL"
        )


class Migration(migrations.Migration):

    dependencies = [
        ('sellers', '0014_variant_gallery'),
    ]

    operations = [
        # Step 1: add nullable slug columns — no index yet.
        migrations.AddField(
            model_name='shop',
            name='slug',
            field=models.SlugField(blank=True, max_length=120, null=True, db_index=False),
        ),
        migrations.AddField(
            model_name='advert',
            name='slug',
            field=models.SlugField(blank=True, max_length=255, null=True, db_index=False),
        ),

        # Step 2: fill slug values before enforcing uniqueness.
        migrations.RunPython(populate_slugs, reverse_code=migrations.RunPython.noop),

        # Step 3: enforce uniqueness.
        #
        # database_operations: idempotent raw SQL on every backend.
        # state_operations:    update Django's migration state so it knows the
        #                      field is now unique=True (no SQL is run for these).
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    add_slug_unique_indexes,
                    reverse_code=migrations.RunPython.noop,
                ),
            ],
            state_operations=[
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
            ],
        ),
    ]
