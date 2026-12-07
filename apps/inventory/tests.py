from datetime import date, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Organization, User
from .models import FoodCategory, HistoricalRecord, InventoryItem, OrganizationAPIKey
from .services import import_inventory_csv
from .data_services import build_historical_dataset, import_historical_csv


class FreshTrackTestCase(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="Test Kitchen", slug="test-kitchen")
        self.user = User.objects.create_user(
            username="operator", password="Strong-password-2026", email="operator@example.test",
            first_name="Test Operator", organization=self.organization,
        )
        self.category = FoodCategory.objects.get(slug="other")

    def make_item(self, **kwargs):
        defaults = {
            "organization": self.organization,
            "created_by": self.user,
            "name": "Test item",
            "category": self.category,
            "quantity": Decimal("5.000"),
            "unit": "kg",
            "reorder_level": Decimal("1.000"),
        }
        defaults.update(kwargs)
        return InventoryItem.objects.create(**defaults)


class ExpiryStateTests(FreshTrackTestCase):
    def test_expired_item_is_marked_expired(self):
        item = self.make_item(expiry_date=timezone.localdate() - timedelta(days=1))
        self.assertEqual(item.expiry_state, "expired")

    def test_item_inside_category_window_is_expiring(self):
        self.category.default_alert_days = 3
        self.category.save()
        item = self.make_item(expiry_date=timezone.localdate() + timedelta(days=2))
        self.assertEqual(item.expiry_state, "expiring")

    def test_item_without_expiry_date_is_not_treated_as_fresh(self):
        item = self.make_item(expiry_date=None)
        self.assertEqual(item.expiry_state, "no-date")


class TenantIsolationTests(FreshTrackTestCase):
    def test_inventory_api_key_only_returns_its_own_workspace(self):
        self.make_item(name="Private test item", sku="PRIVATE-1")
        another_org = Organization.objects.create(name="Other Kitchen", slug="other-kitchen")
        other_user = User.objects.create_user(username="other", password="Strong-password-2026", organization=another_org)
        InventoryItem.objects.create(
            organization=another_org, created_by=other_user, name="Other tenant item",
            category=self.category, quantity=Decimal("9"), unit="kg", sku="OTHER-1",
        )
        _, raw_key = OrganizationAPIKey.issue(organization=self.organization, user=self.user, name="Test POS")
        client = APIClient()
        response = client.get("/api/v1/inventory/", HTTP_X_API_KEY=raw_key)
        self.assertEqual(response.status_code, 200)
        names = [row["name"] for row in response.data["results"]]
        self.assertEqual(names, ["Private test item"])

    def test_csv_import_writes_inventory_items(self):
        csv_text = (
            "name,category,quantity,unit,expiry_date,sku,barcode,received_date,reorder_level,storage_location,alert_days,notes\n"
            "Apples,Other,3.5,kg,2026-12-01,APPLE-1,89000001,2026-10-01,1,Produce shelf,,Keep cool\n"
        )
        uploaded = SimpleUploadedFile("inventory.csv", csv_text.encode("utf-8"), content_type="text/csv")
        result = import_inventory_csv(uploaded, organization=self.organization, actor=self.user)
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["errors"], [])
        self.assertTrue(InventoryItem.objects.filter(organization=self.organization, sku="APPLE-1").exists())


class WorkspacePageTests(FreshTrackTestCase):
    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_dashboard_loads_for_workspace_user(self):
        self.client.login(username="operator", password="Strong-password-2026")
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Kitchen")

class HistoricalDataFoundationTests(FreshTrackTestCase):
    def make_history_item(self, *, name="Tomatoes", sku="TOM-1", unit="kg"):
        return self.make_item(name=name, sku=sku, unit=unit)

    def test_historical_csv_import_adds_dated_records_without_changing_stock(self):
        item = self.make_history_item(sku="TOM-CSV")
        before = item.quantity
        csv_text = (
            "record_type,record_date,sku,item_id,quantity,unit,reference,unit_price,waste_reason,source,notes\n"
            "sale,2026-10-01,TOM-CSV,,3.5,kg,SALE-LINE-1,2.50,,pos,POS export\n"
            "waste,2026-10-02,TOM-CSV,,1,kg,WASTE-LINE-1,,,csv,spoiled\n"
        )
        uploaded = SimpleUploadedFile("history.csv", csv_text.encode("utf-8"), content_type="text/csv")
        result = import_historical_csv(uploaded, organization=self.organization, actor=self.user)
        self.assertEqual(result["imported"], 2)
        self.assertEqual(result["errors"], [])
        self.assertEqual(HistoricalRecord.objects.filter(organization=self.organization).count(), 2)
        item.refresh_from_db()
        self.assertEqual(item.quantity, before, "Historical import must not mutate on-hand stock.")

    def test_historical_csv_with_header_only_is_rejected(self):
        uploaded = SimpleUploadedFile(
            "empty-history.csv",
            b"record_type,record_date,sku,item_id,quantity,unit,reference,unit_price,waste_reason,source,notes\n",
            content_type="text/csv",
        )
        with self.assertRaisesMessage(ValueError, "no non-empty data rows"):
            import_historical_csv(uploaded, organization=self.organization, actor=self.user)

    def test_historical_csv_rejects_item_from_another_workspace(self):
        other_org = Organization.objects.create(name="Other Kitchen", slug="other-kitchen-history")
        other_user = User.objects.create_user(username="other_history", password="Strong-password-2026", organization=other_org)
        self.make_history_item(sku="LOCAL-TOM")
        other_item = InventoryItem.objects.create(
            organization=other_org, created_by=other_user, name="Private tomatoes", category=self.category,
            quantity=Decimal("5"), unit="kg", sku="PRIVATE-TOM",
        )
        csv_text = (
            "record_type,record_date,sku,item_id,quantity,unit,reference,unit_price,waste_reason,source,notes\n"
            f"sale,2026-10-01,PRIVATE-TOM,{other_item.pk},1,kg,OTHER-REF,,,csv,\n"
        )
        uploaded = SimpleUploadedFile("history.csv", csv_text.encode("utf-8"), content_type="text/csv")
        result = import_historical_csv(uploaded, organization=self.organization, actor=self.user)
        self.assertEqual(result["imported"], 0)
        self.assertEqual(len(result["errors"]), 1)
        self.assertFalse(HistoricalRecord.objects.filter(organization=self.organization).exists())

    def test_daily_dataset_aggregates_records_and_optionally_fills_internal_gaps(self):
        item = self.make_history_item(sku="TOM-DATA")
        HistoricalRecord.objects.create(
            organization=self.organization, item=item, record_type=HistoricalRecord.RecordType.SALE,
            record_date=date(2026, 10, 1), quantity=Decimal("10"), unit="kg",
            unit_price=Decimal("2.00"), created_by=self.user,
        )
        HistoricalRecord.objects.create(
            organization=self.organization, item=item, record_type=HistoricalRecord.RecordType.PURCHASE,
            record_date=date(2026, 10, 1), quantity=Decimal("12"), unit="kg",
            unit_price=Decimal("1.00"), created_by=self.user,
        )
        HistoricalRecord.objects.create(
            organization=self.organization, item=item, record_type=HistoricalRecord.RecordType.WASTE,
            record_date=date(2026, 10, 3), quantity=Decimal("2"), unit="kg",
            waste_reason="Spoiled", created_by=self.user,
        )
        rows = build_historical_dataset(
            organization=self.organization,
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 3),
            grain="daily", fill_missing_dates=True,
        )
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["sales_quantity"], Decimal("10"))
        self.assertEqual(rows[0]["purchase_quantity"], Decimal("12"))
        self.assertEqual(rows[0]["sales_value"], Decimal("20.00"))
        self.assertEqual(rows[1]["zero_filled_days"], 1)
        self.assertEqual(rows[1]["record_count"], 0)
        self.assertEqual(rows[2]["waste_quantity"], Decimal("2"))

    def test_weekly_dataset_sums_observations_by_monday_week(self):
        item = self.make_history_item(sku="TOM-WEEK")
        for day, quantity in ((1, "2"), (3, "5")):
            HistoricalRecord.objects.create(
                organization=self.organization, item=item, record_type=HistoricalRecord.RecordType.SALE,
                record_date=date(2026, 10, day), quantity=Decimal(quantity), unit="kg",
                created_by=self.user,
            )
        rows = build_historical_dataset(
            organization=self.organization,
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 7),
            grain="weekly", fill_missing_dates=False,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sales_quantity"], Decimal("7"))
        self.assertEqual(rows[0]["sales_records"], 2)
        self.assertEqual(rows[0]["observed_days"], 2)

    def test_dataset_only_includes_current_organization_records(self):
        item = self.make_history_item(sku="OWN-TOM")
        HistoricalRecord.objects.create(
            organization=self.organization, item=item, record_type=HistoricalRecord.RecordType.SALE,
            record_date=date(2026, 10, 1), quantity=Decimal("2"), unit="kg",
            created_by=self.user,
        )
        other_org = Organization.objects.create(name="Other Store", slug="other-store-hist")
        other_user = User.objects.create_user(username="other_store_hist", password="Strong-password-2026", organization=other_org)
        other_item = InventoryItem.objects.create(
            organization=other_org, created_by=other_user, name="Other product", category=self.category,
            quantity=Decimal("4"), unit="kg", sku="OTHER-PRODUCT",
        )
        HistoricalRecord.objects.create(
            organization=other_org, item=other_item, record_type=HistoricalRecord.RecordType.SALE,
            record_date=date(2026, 10, 1), quantity=Decimal("90"), unit="kg",
            created_by=other_user,
        )
        rows = build_historical_dataset(
            organization=self.organization,
            start_date=date(2026, 10, 1), end_date=date(2026, 10, 2),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["item_name"], "Tomatoes")
        self.assertEqual(rows[0]["sales_quantity"], Decimal("2"))

    def test_data_lab_page_loads_for_workspace_user(self):
        self.client.login(username="operator", password="Strong-password-2026")
        response = self.client.get(reverse("data_lab"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Historical data lab")
        self.assertContains(response, "No historical data yet")

    def test_manual_historical_record_does_not_change_on_hand_quantity(self):
        item = self.make_history_item(sku="MANUAL-TOM")
        before = item.quantity
        self.client.login(username="operator", password="Strong-password-2026")
        response = self.client.post(reverse("historical_record_create"), {
            "record_type": "sale",
            "item": str(item.pk),
            "record_date": "2026-10-20",
            "quantity": "2.000",
            "unit": "kg",
            "reference": "MANUAL-SALE-001",
            "unit_price": "3.50",
            "waste_reason": "",
            "notes": "Historical source entry",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(HistoricalRecord.objects.filter(organization=self.organization, item=item, reference="MANUAL-SALE-001").exists())
        item.refresh_from_db()
        self.assertEqual(item.quantity, before)

