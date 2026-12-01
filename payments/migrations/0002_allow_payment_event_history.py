from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('payments', '0001_initial'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='paymentevent',
            name='unique_payment_event_type',
        ),
    ]
