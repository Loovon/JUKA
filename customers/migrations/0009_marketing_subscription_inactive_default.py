from django.db import migrations, models


def deactivate_unconfirmed(apps, schema_editor):
    MarketingSubscription = apps.get_model("customers", "MarketingSubscription")
    MarketingSubscription.objects.filter(is_confirmed=False).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("customers", "0008_marketingsubscription")]

    operations = [
        migrations.RunPython(deactivate_unconfirmed, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="marketingsubscription",
            name="is_active",
            field=models.BooleanField(default=False),
        ),
    ]
