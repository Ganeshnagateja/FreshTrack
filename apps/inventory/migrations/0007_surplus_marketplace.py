import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_organization_kind"),
        ("inventory", "0006_mark_synthetic_demo_source"),
    ]

    operations = [
        migrations.AlterField(
            model_name="inventorytransaction",
            name="kind",
            field=models.CharField(
                choices=[
                    ("created", "Item created"),
                    ("received", "Stock received"),
                    ("used", "Stock used"),
                    ("wasted", "Marked as waste"),
                    ("adjusted", "Stock adjusted"),
                    ("imported", "Imported from CSV"),
                    ("discarded", "Item archived"),
                    ("donated", "Donated through surplus exchange"),
                ],
                max_length=12,
            ),
        ),
        migrations.CreateModel(
            name="SurplusListing",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("pickup_location", models.CharField(max_length=220)),
                ("available_until", models.DateTimeField(blank=True, null=True)),
                ("status", models.CharField(choices=[("available", "Available"), ("requested", "Pickup requested"), ("accepted", "Pickup accepted"), ("completed", "Donation completed"), ("cancelled", "Cancelled")], default="available", max_length=12)),
                ("note", models.CharField(blank=True, max_length=240)),
                ("requested_at", models.DateTimeField(blank=True, null=True)),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_surplus_listings", to=settings.AUTH_USER_MODEL)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="surplus_listings", to="inventory.inventoryitem")),
                ("organization", models.ForeignKey(help_text="Restaurant / donor workspace.", on_delete=django.db.models.deletion.CASCADE, related_name="surplus_listings", to="accounts.organization")),
                ("recipient_organization", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="received_surplus_listings", to="accounts.organization")),
            ],
            options={"ordering": ["available_until", "-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="surpluslisting",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="surplus_listing_quantity_positive"),
        ),
        migrations.AddIndex(
            model_name="surpluslisting",
            index=models.Index(fields=["status", "available_until"], name="surplus_listing_status_idx"),
        ),
        migrations.AddIndex(
            model_name="surpluslisting",
            index=models.Index(fields=["organization", "status"], name="surplus_listing_org_status_idx"),
        ),
    ]
