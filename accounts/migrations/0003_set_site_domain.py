"""
Data migration: set the Django Sites framework domain to juka.co.ke.
Required for allauth Google OAuth callbacks to resolve correctly in production.
Safe to run multiple times (uses update, not create).
"""
from django.db import migrations


def set_site_domain(apps, schema_editor):
    Site = apps.get_model('sites', 'Site')
    Site.objects.filter(id=1).update(domain='juka.co.ke', name='JUKA Marketplace')


def reverse_site_domain(apps, schema_editor):
    # Restores to Django's default; does not delete any data.
    Site = apps.get_model('sites', 'Site')
    Site.objects.filter(id=1).update(domain='example.com', name='example.com')


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_customuser_phone_number'),
        ('sites', '0002_alter_domain_unique'),
    ]

    operations = [
        migrations.RunPython(set_site_domain, reverse_site_domain),
    ]
