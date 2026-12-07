from django.test import TestCase
from django.urls import reverse

from .models import Organization, User


class PublicPortalAndLoginTests(TestCase):
    def setUp(self):
        self.restaurant_org = Organization.objects.create(
            name="Sample Bistro", slug="sample-bistro-test", kind=Organization.Kind.RESTAURANT
        )
        self.ngo_org = Organization.objects.create(
            name="Community Table", slug="community-table-test", kind=Organization.Kind.NGO
        )
        self.restaurant_user = User.objects.create_user(
            username="restaurantuser", password="FreshTrack-safe-pass-438", organization=self.restaurant_org
        )
        self.ngo_user = User.objects.create_user(
            username="ngouser", password="FreshTrack-safe-pass-439", organization=self.ngo_org
        )

    def test_root_displays_public_landing(self):
        response = self.client.get(reverse("landing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Make food count")
        self.assertContains(response, reverse("restaurant_login"))
        self.assertContains(response, reverse("ngo_login"))

    def test_registration_kind_sets_workspace_type(self):
        response = self.client.post(reverse("register_kind", kwargs={"kind": "ngo"}), {
            "organization_name": "New Community Kitchen",
            "first_name": "Demo",
            "email": "demo-ngo@example.com",
            "username": "newngouser",
            "password1": "Kitchen-safe-pass-2026!",
            "password2": "Kitchen-safe-pass-2026!",
        })
        self.assertEqual(response.status_code, 302)
        new_user = User.objects.get(username="newngouser")
        self.assertEqual(new_user.organization.kind, Organization.Kind.NGO)
        self.assertEqual(response.url, reverse("ngo_dashboard"))

    def test_restaurant_login_cannot_use_ngo_portal(self):
        response = self.client.post(reverse("ngo_login"), {
            "username": "restaurantuser", "password": "FreshTrack-safe-pass-438"
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not registered for the NGO")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_ngo_login_redirects_to_ngo_dashboard(self):
        response = self.client.post(reverse("ngo_login"), {
            "username": "ngouser", "password": "FreshTrack-safe-pass-439"
        })
        self.assertRedirects(response, reverse("ngo_dashboard"))

    def test_regular_user_cannot_open_admin_console(self):
        self.client.force_login(self.restaurant_user)
        response = self.client.get(reverse("admin_console"))
        self.assertEqual(response.status_code, 403)


class PlatformAdministrationTests(TestCase):
    def test_superuser_can_delete_workspace_and_associated_records(self):
        from decimal import Decimal
        from django.utils import timezone
        from apps.inventory.models import FoodCategory, InventoryItem

        org = Organization.objects.create(
            name="Delete Me Foods", slug="delete-me-foods", kind=Organization.Kind.RESTAURANT
        )
        business_user = User.objects.create_user(
            username="delete-me-user", password="Strong-workspace-pass-2026", organization=org
        )
        category = FoodCategory.objects.first() or FoodCategory.objects.create(
            name="Admin Test Produce", slug="admin-test-produce"
        )
        item = InventoryItem.objects.create(
            organization=org, name="Delete Me Tomatoes", sku="DEL-TOM-001", category=category,
            quantity=Decimal("3.000"), unit=InventoryItem.Unit.KG, reorder_level=Decimal("0.000"),
            received_date=timezone.localdate(), created_by=business_user,
        )
        admin_user = User.objects.create_superuser(
            username="platformadmin", email="platformadmin@example.com", password="Strong-admin-pass-2026"
        )
        self.client.force_login(admin_user)
        response = self.client.post(reverse("delete_organization", args=[org.pk]), {"confirm_name": org.name})
        self.assertRedirects(response, reverse("admin_console"))
        self.assertFalse(Organization.objects.filter(pk=org.pk).exists())
        self.assertFalse(User.objects.filter(pk=business_user.pk).exists())
        self.assertFalse(InventoryItem.objects.filter(pk=item.pk).exists())
