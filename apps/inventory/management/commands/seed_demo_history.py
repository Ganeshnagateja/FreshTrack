"""Add an explicitly synthetic, idempotent history sample to one workspace.

Example: python manage.py seed_demo_history --organization-id 1 --days 365
Never run this against a production workspace: the command creates clearly
labelled DEMO inventory items and synthetic history for demonstration only.
"""
from __future__ import annotations

import csv
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Organization
from apps.inventory.models import FoodCategory, HistoricalRecord, InventoryItem, InventoryTransaction
from apps.inventory.services import create_transaction


class Command(BaseCommand):
    help = "Seed clearly labelled synthetic demo inventory and historical activity for one workspace."

    def add_arguments(self, parser):
        parser.add_argument("--organization-id", type=int, help="Target organization database ID.")
        parser.add_argument("--organization-slug", help="Target organization slug.")
        parser.add_argument("--days", type=int, default=365, help="How many recent demo history days to load (56–1095; default 365).")

    def handle(self, *args, **options):
        if bool(options.get("organization_id")) == bool(options.get("organization_slug")):
            raise CommandError("Provide exactly one of --organization-id or --organization-slug.")
        days = options["days"]
        if not 56 <= days <= 1095:
            raise CommandError("--days must be between 56 and 1095.")
        try:
            organization = (Organization.objects.get(pk=options["organization_id"]) if options.get("organization_id")
                            else Organization.objects.get(slug=options["organization_slug"]))
        except Organization.DoesNotExist as exc:
            raise CommandError("The requested organization was not found.") from exc

        source_path = Path(__file__).resolve().parents[4] / "ml_service" / "data" / "synthetic_daily_sales.csv"
        if not source_path.exists():
            raise CommandError(f"Synthetic demo dataset not found: {source_path}")
        with source_path.open("r", newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            raise CommandError("The bundled demo dataset is empty.")
        source_end = max(date.fromisoformat(row["date"]) for row in rows)
        today = timezone.localdate()
        shift_days = (today - source_end).days
        source_start = source_end - timedelta(days=days - 1)
        chosen = [row for row in rows if date.fromisoformat(row["date"]) >= source_start]
        if not chosen:
            raise CommandError("No records matched the requested demo range.")
        by_sku = {}
        for row in chosen:
            by_sku.setdefault(row["sku"], []).append(row)

        item_by_sku = {}
        made_items = 0
        for sku, product_rows in by_sku.items():
            sample = product_rows[-1]
            category = FoodCategory.objects.filter(name=sample["category"]).first()
            if category is None:
                raise CommandError(f"Food category '{sample['category']}' is missing. Run migrations first.")
            item = InventoryItem.objects.filter(organization=organization, sku=sku).first()
            if item is not None and not (item.notes or "").startswith("SYNTHETIC DEMO ITEM"):
                raise CommandError(
                    f"SKU '{sku}' already belongs to a non-demo inventory item ('{item.name}'). "
                    "The demo loader will not attach synthetic sales to a real item. Rename that SKU or use a separate demo workspace."
                )
            if item is None:
                sales_values = sorted(float(row["sales_quantity"]) for row in product_rows[-28:])
                median_demand = Decimal(str(sales_values[len(sales_values) // 2])).quantize(Decimal("0.001"))
                on_hand = Decimal(sample["on_hand_stock"]).quantize(Decimal("0.001"))
                capacity = Decimal(sample["storage_capacity"]).quantize(Decimal("0.001"))
                if category.perishability == FoodCategory.Perishability.HIGH:
                    expiry_offset = [1, 2, 4, 8][len(item_by_sku) % 4]
                elif category.perishability == FoodCategory.Perishability.MEDIUM:
                    expiry_offset = 20 + (len(item_by_sku) % 14)
                else:
                    expiry_offset = 180
                item = InventoryItem.objects.create(
                    organization=organization, created_by=None,
                    name=f"{sample['product_name']} (Demo)", sku=sku,
                    category=category, quantity=on_hand, unit=sample["unit"],
                    reorder_level=(median_demand * Decimal("0.5")).quantize(Decimal("0.001")),
                    safety_stock_quantity=(median_demand * Decimal("1.5")).quantize(Decimal("0.001")),
                    storage_capacity=capacity, lead_time_days=2 + (len(item_by_sku) % 3),
                    received_date=today - timedelta(days=1), expiry_date=today + timedelta(days=expiry_offset),
                    notes="SYNTHETIC DEMO ITEM — generated data for testing model workflows, not a real product record.",
                    status=InventoryItem.Status.ACTIVE if on_hand > 0 else InventoryItem.Status.DEPLETED,
                )
                create_transaction(item=item, organization=organization, actor=None,
                    kind=InventoryTransaction.Kind.CREATED, delta=on_hand, after=on_hand,
                    note="SYNTHETIC DEMO ITEM created by seed_demo_history")
                made_items += 1
            item_by_sku[sku] = item

        records = []
        for sku, product_rows in by_sku.items():
            item = item_by_sku[sku]
            for row in product_rows:
                shifted = date.fromisoformat(row["date"]) + timedelta(days=shift_days)
                if shifted > today:
                    continue
                demo_suffix = f"{sku.replace('DEMO-', '')}-{shifted:%Y%m%d}"
                event_specs = [
                    (HistoricalRecord.RecordType.SALE, row["sales_quantity"], row["unit_price"], "sale"),
                    (HistoricalRecord.RecordType.PURCHASE, row["purchase_quantity"], row["unit_price"], "purchase"),
                    (HistoricalRecord.RecordType.WASTE, row["waste_quantity"], "", "waste"),
                ]
                for record_type, raw_quantity, raw_price, code in event_specs:
                    quantity = Decimal(raw_quantity or "0")
                    if quantity <= 0:
                        continue
                    price = Decimal(raw_price) if raw_price else None
                    records.append(HistoricalRecord(
                        organization=organization, item=item, record_type=record_type,
                        record_date=shifted, quantity=quantity.quantize(Decimal("0.001")),
                        unit=row["unit"], reference=f"DEMO-{demo_suffix}-{code.upper()}",
                        unit_price=price, waste_reason="synthetic spoilage sample" if code == "waste" else "",
                        source=HistoricalRecord.Source.DEMO,
                        notes="SYNTHETIC DEMO DATA — generated for development; not a real transaction.",
                        created_by=None,
                    ))
        before = HistoricalRecord.objects.filter(organization=organization).count()
        with transaction.atomic():
            for offset in range(0, len(records), 1000):
                HistoricalRecord.objects.bulk_create(records[offset:offset + 1000], batch_size=1000, ignore_conflicts=True)
        after = HistoricalRecord.objects.filter(organization=organization).count()
        added_records = after - before
        self.stdout.write(self.style.SUCCESS(
            f"Synthetic demo seed completed for workspace '{organization.name}'. Created {made_items} demo inventory item(s); added {added_records:,} historical record(s)."
        ))
        self.stdout.write(self.style.WARNING(
            "All seeded records are synthetic and clearly labelled. Do not report their model metrics as evidence of real-store performance. Re-running is idempotent for historical references; existing item quantities are not overwritten."
        ))
