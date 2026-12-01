from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('escrow', '0003_add_commission_fields'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='escrowtransaction',
            name='unique_escrow_event_type',
        ),
    ]
