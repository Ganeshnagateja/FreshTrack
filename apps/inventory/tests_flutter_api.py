import json
from decimal import Decimal
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.utils import timezone
from django.urls import reverse

from apps.accounts.models import Organization
from .models import FoodCategory, InventoryItem, InventoryTransaction, ForecastRun


User = get_user_model()


class FlutterApiTenantTests(TestCase):
    def setUp(self):
        self.restaurant = Organization.objects.create(name="Restaurant A", slug="restaurant-a", kind="restaurant")
        self.other_restaurant = Organization.objects.create(name="Restaurant B", slug="restaurant-b", kind="restaurant")
        self.ngo = Organization.objects.create(name="NGO A", slug="ngo-a", kind="ngo")
        self.user = User.objects.create_user(username="restaurant-user", password="TestPassword123", organization=self.restaurant)
        self.ngo_user = User.objects.create_user(username="ngo-user", password="TestPassword123", organization=self.ngo)
        self.category = FoodCategory.objects.create(name="API Test Category", slug="api-test-category")
        self.item = InventoryItem.objects.create(
            organization=self.restaurant, name="Rice", category=self.category,
            quantity=Decimal("12.000"), unit="kg", reorder_level=Decimal("2.000"),
            created_by=self.user,
        )
        self.other_item = InventoryItem.objects.create(
            organization=self.other_restaurant, name="Flour", category=self.category,
            quantity=Decimal("8.000"), unit="kg",
        )
        self.client = Client()
        self.client.force_login(self.user)

    def test_inventory_api_is_tenant_scoped(self):
        response = self.client.get("/api/v1/flutter/inventory/")
        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in response.json()]
        self.assertIn(self.item.pk, ids)
        self.assertNotIn(self.other_item.pk, ids)

    def test_inventory_create_accepts_real_category_id(self):
        response = self.client.post(
            "/api/v1/flutter/inventory/",
            data=json.dumps({"name": "Brown bread", "category": self.category.pk,
                             "quantity": 200, "unit": "pcs"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["category"], self.category.pk)
        self.assertTrue(InventoryItem.objects.filter(
            organization=self.restaurant, name="Brown bread", category=self.category,
        ).exists())

    def test_inventory_create_returns_clear_error_for_unknown_category(self):
        response = self.client.post(
            "/api/v1/flutter/inventory/",
            data=json.dumps({"name": "Brown bread", "category": 999999,
                             "quantity": 200, "unit": "pcs"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("selected food category does not exist", response.json()["error"].lower())

    def test_ngo_cannot_access_restaurant_inventory(self):
        self.client.force_login(self.ngo_user)
        response = self.client.get("/api/v1/flutter/inventory/")
        self.assertEqual(response.status_code, 403)

    def test_stock_adjustment_writes_transaction(self):
        response = self.client.post(
            f"/api/v1/flutter/inventory/{self.item.pk}/adjust/",
            data=json.dumps({"action": "received", "quantity": "3.5", "note": "API test"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("15.500"))
        self.assertTrue(InventoryTransaction.objects.filter(
            item=self.item, kind=InventoryTransaction.Kind.RECEIVED,
            quantity_delta=Decimal("3.500"),
        ).exists())

    def test_analytics_handles_forecast_without_optional_assessments(self):
        today = timezone.localdate()
        run = ForecastRun.objects.create(
            organization=self.restaurant, item=self.item, created_by=self.user,
            model_name="test_model", horizon_days=7, history_points=56,
            history_start=today - timedelta(days=55), history_end=today,
            validation_metrics={"mae": 1.2},
        )
        response = self.client.get("/api/v1/flutter/analytics/")
        self.assertEqual(response.status_code, 200, response.content)
        row = next(entry for entry in response.json() if entry["id"] == run.pk)
        self.assertIsNone(row["risk"])
        self.assertIsNone(row["reorder"])
        self.assertEqual(row["points"], [])

    def test_unknown_tenant_item_is_not_editable(self):
        response = self.client.get(f"/api/v1/flutter/inventory/{self.other_item.pk}/")
        self.assertEqual(response.status_code, 404)
