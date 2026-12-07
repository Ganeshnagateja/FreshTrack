from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0010_redistribution_coordination")]

    operations = [
        migrations.AddField(
            model_name="surpluslisting",
            name="available_from",
            field=models.DateTimeField(blank=True, help_text="Blank means the offer is available immediately.", null=True),
        ),
        migrations.AddField(
            model_name="surpluslisting",
            name="pickup_latitude",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True),
        ),
        migrations.AddField(
            model_name="surpluslisting",
            name="pickup_longitude",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True),
        ),
        migrations.AddIndex(
            model_name="surpluslisting",
            index=models.Index(fields=["status", "available_from", "available_until"], name="surplus_window_idx"),
        ),
    ]
