import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("inventory", "0002_seed_food_categories"),
    ]

    operations = [
        migrations.CreateModel(
            name="SurplusDonationLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("status", models.CharField(choices=[("identified", "Surplus identified"), ("donated", "Donated"), ("cancelled", "Cancelled")], default="identified", max_length=12)),
                ("note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="surplus_donation_logs", to="inventory.inventoryitem")),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="surplus_donation_logs", to="accounts.organization")),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="surplus_donation_logs", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="surplusdonationlog",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="surplus_log_quantity_positive"),
        ),
        migrations.AddIndex(
            model_name="surplusdonationlog",
            index=models.Index(fields=["organization", "status", "-created_at"], name="surplus_org_status_idx"),
        ),
    ]
