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


def ensure_slug_columns(apps, schema_editor):
    """
    On PostgreSQL only: add slug columns idempotently so the migration is safe
    to re-run on a database where a previous partial attempt already added them.

    On SQLite and other backends: do nothing — the preceding AddField operations
    already created the columns via Django's normal schema editor.

    PostgreSQL's ADD COLUMN IF NOT EXISTS (≥9.6) makes this fully idempotent.
    """
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute(
        "ALTER TABLE sellers_shop "
        "ADD COLUMN IF NOT EXISTS slug varchar(120) NULL"
    )
    schema_editor.execute(
        "ALTER TABLE sellers_advert "
        "ADD COLUMN IF NOT EXISTS slug varchar(255) NULL"
    )


def add_slug_unique_indexes(apps, schema_editor):
    """
    Create UNIQUE indexes for slug on sellers_shop and sellers_advert using
    IF NOT EXISTS — idempotent on any database that has been partially migrated.

    We use raw SQL instead of AlterField because on PostgreSQL, AlterField
    unconditionally emits a secondary varchar_pattern_ops (_like) index whenever
    it detects a uniqueness change, causing 'relation already exists' errors on
    re-runs.  IF NOT EXISTS avoids this entirely.
    """
    vendor = schema_editor.connection.vendor

    schema_editor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS sellers_shop_slug_96ffc67a_uniq "
        "ON sellers_shop (slug)"
    )
    if vendor == 'postgresql':
        schema_editor.execute(
            "CREATE INDEX IF NOT EXISTS sellers_shop_slug_96ffc67a_like "
            "ON sellers_shop (slug varchar_pattern_ops)"
        )
        schema_editor.execute(
            "ALTER TABLE sellers_shop ALTER COLUMN slug SET NOT NULL"
        )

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
        # ── Step 1a: add nullable slug columns via Django's normal AddField ──
        # This runs real SQL on SQLite and other backends.
        # On PostgreSQL the SQL is also run here on a fresh database.
        migrations.AddField(
            model_name='shop',
            name='slug',
            field=models.SlugField(blank=True, max_length=120, null=True,
                                   db_index=False),
        ),
        migrations.AddField(
            model_name='advert',
            name='slug',
            field=models.SlugField(blank=True, max_length=255, null=True,
                                   db_index=False),
        ),

        # ── Step 1b: PostgreSQL partial-run guard ─────────────────────────────
        # If the AddField steps above failed on a previous run (e.g. connection
        # drop during deployment) and were retried, the columns may already
        # exist.  This RunPython re-adds them with IF NOT EXISTS, making the
        # migration safe to re-run.  On SQLite this is a no-op.
        migrations.RunPython(
            ensure_slug_columns,
            reverse_code=migrations.RunPython.noop,
        ),

        # ── Step 2: populate slug values before enforcing uniqueness ──────────
        migrations.RunPython(populate_slugs, reverse_code=migrations.RunPython.noop),

        # ── Step 3: enforce uniqueness ────────────────────────────────────────
        # database_operations: idempotent raw SQL (IF NOT EXISTS on all backends)
        # state_operations:    tell Django the field is now unique=True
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
