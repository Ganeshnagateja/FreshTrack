from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_organization_kind")]

    operations = [
        migrations.AddField("organization", "address", models.CharField(blank=True, default="", max_length=220)),
        migrations.AddField("organization", "city", models.CharField(blank=True, default="", max_length=100)),
        migrations.AddField("organization", "state", models.CharField(blank=True, default="", max_length=100)),
        migrations.AddField("organization", "postal_code", models.CharField(blank=True, default="", max_length=16)),
        migrations.AddField("organization", "contact_phone", models.CharField(blank=True, default="", max_length=24)),
        migrations.AddField("organization", "latitude", models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True)),
        migrations.AddField("organization", "longitude", models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True)),
    ]
