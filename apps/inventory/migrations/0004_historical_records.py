# Generated as part of the historical-data foundation (no AI dependencies).
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("inventory", "0003_surplus_donation_log"),
    ]

    operations = [
        migrations.CreateModel(
            name="HistoricalRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("record_type", models.CharField(choices=[("sale", "Sales"), ("purchase", "Purchases / receipts"), ("waste", "Waste")], max_length=10)),
                ("record_date", models.DateField(help_text="The date the sale, receipt, or waste event occurred.")),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("unit", models.CharField(choices=[("kg", "Kilograms (kg)"), ("g", "Grams (g)"), ("L", "Litres (L)"), ("ml", "Millilitres (ml)"), ("pcs", "Pieces"), ("box", "Boxes"), ("pack", "Packs")], max_length=8)),
                ("reference", models.CharField(blank=True, default="", help_text="Optional unique line/event reference within this workspace and record type.", max_length=100)),
                ("unit_price", models.DecimalField(blank=True, decimal_places=2, help_text="Optional sale price or purchase cost per unit. Not needed for quantity forecasts.", max_digits=12, null=True)),
                ("waste_reason", models.CharField(blank=True, default="", max_length=160)),
                ("source", models.CharField(choices=[("manual", "Manual entry"), ("csv", "CSV import"), ("pos", "POS export"), ("other", "Other source")], default="manual", max_length=10)),
                ("notes", models.CharField(blank=True, default="", max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_historical_records", to=settings.AUTH_USER_MODEL)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="historical_records", to="inventory.inventoryitem")),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="historical_records", to="accounts.organization")),
            ],
            options={"ordering": ["-record_date", "-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="historicalrecord",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="hist_record_quantity_positive"),
        ),
        migrations.AddConstraint(
            model_name="historicalrecord",
            constraint=models.CheckConstraint(condition=models.Q(("unit_price__isnull", True), ("unit_price__gte", 0), _connector="OR"), name="hist_record_unit_price_nonnegative"),
        ),
        migrations.AddConstraint(
            model_name="historicalrecord",
            constraint=models.UniqueConstraint(condition=models.Q(("reference", ""), _negated=True), fields=("organization", "record_type", "reference"), name="uniq_hist_org_type_ref"),
        ),
        migrations.AddIndex(
            model_name="historicalrecord",
            index=models.Index(fields=["organization", "record_date"], name="hist_org_date_idx"),
        ),
        migrations.AddIndex(
            model_name="historicalrecord",
            index=models.Index(fields=["organization", "item", "record_date"], name="hist_org_item_date_idx"),
        ),
        migrations.AddIndex(
            model_name="historicalrecord",
            index=models.Index(fields=["organization", "record_type", "record_date"], name="hist_org_type_date_idx"),
        ),
    ]
