from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import FoodCategory, InventoryItem, InventoryTransaction
from apps.inventory.services import create_transaction


class Command(BaseCommand):
    help = "Create example food inventory records for an existing FreshTrack user."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True, help="Existing FreshTrack username that owns the workspace.")

    def handle(self, *args, **options):
        try:
            user = User.objects.select_related("organization").get(username=options["username"])
        except User.DoesNotExist as exc:
            raise CommandError("User not found. Register at /accounts/register/ first.") from exc
        if not user.organization_id:
            raise CommandError("This user is not connected to a workspace.")
        org = user.organization
        if InventoryItem.objects.filter(organization=org).exists():
            raise CommandError("This workspace already has inventory. Refusing to add duplicate demo items.")

        today = timezone.localdate()
        sample = [
            ("Baby spinach", "Vegetables & Fruits", "8.500", "kg", 2, "VEG-001", "890100000001", "Cold room A", "Keep chilled"),
            ("Whole milk", "Dairy & Eggs", "18.000", "L", 1, "DAI-014", "890100000014", "Chiller 1", "First-in, first-out"),
            ("Sourdough loaf", "Bakery", "12.000", "pcs", 3, "BAK-007", "890100000007", "Bakery shelf", ""),
            ("Brown rice", "Dry Goods & Grains", "35.000", "kg", 60, "DRY-021", "890100000021", "Dry store B", "Keep sealed"),
            ("Paneer", "Dairy & Eggs", "6.000", "kg", -1, "DAI-031", "890100000031", "Chiller 2", "Review immediately"),
            ("Tomatoes", "Vegetables & Fruits", "2.000", "kg", 5, "VEG-009", "890100000009", "Cold room A", ""),
            ("Frozen peas", "Frozen Foods", "20.000", "kg", 120, "FRZ-003", "890100000003", "Freezer 1", "Maintain frozen storage"),
            ("Olive oil", "Pantry & Dry Goods", "3.000", "L", 90, "PAN-004", "890100000004", "Dry store A", ""),
        ]
        created = 0
        for name, category_name, qty, unit, day_offset, sku, barcode, location, notes in sample:
            category = FoodCategory.objects.filter(name=category_name).first()
            if not category:
                category = FoodCategory.objects.filter(name__icontains=category_name.split(" & ")[0]).first()
            if not category:
                category = FoodCategory.objects.get(slug="other")
            quantity = Decimal(qty)
            item = InventoryItem.objects.create(
                organization=org,
                created_by=user,
                name=name,
                category=category,
                quantity=quantity,
                unit=unit,
                expiry_date=today + timedelta(days=day_offset),
                received_date=today - timedelta(days=10 if day_offset < 0 else 2),
                sku=sku,
                barcode=barcode,
                reorder_level=Decimal("4.000"),
                storage_location=location,
                notes=notes,
                status=InventoryItem.Status.ACTIVE,
            )
            create_transaction(item=item, organization=org, actor=user, kind=InventoryTransaction.Kind.CREATED, delta=quantity, after=quantity, note="Example demo inventory")
            created += 1
        self.stdout.write(self.style.SUCCESS(f"Created {created} sample items in {org.name}."))
