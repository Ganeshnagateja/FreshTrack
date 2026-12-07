from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Organization, User
from .forms import DonationFeedbackForm
from .models import (
    DonationFeedback, FoodCategory, HistoricalRecord, InventoryItem, InventoryTransaction,
    PurchaseCommitment, SurplusDonationLog, SurplusListing,
    NGOFoodRequirement, PickupAppointment, PickupScheduleEvent, PlatformNotification,
)
from .matching import haversine_km, score_listing_for_ngo


class SurplusExchangeTests(TestCase):
    def test_donation_feedback_form_loads_rating_choices(self):
        form = DonationFeedbackForm()
        expected = [
            (1, "1 — Poor"),
            (2, "2 — Below expectations"),
            (3, "3 — Good"),
            (4, "4 — Very good"),
            (5, "5 — Excellent"),
        ]
        for field_name in (
            "food_condition_rating",
            "taste_rating",
            "packaging_rating",
            "pickup_experience_rating",
            "overall_rating",
        ):
            self.assertEqual(list(form.fields[field_name].choices), expected)

    def setUp(self):
        self.restaurant_org = Organization.objects.create(
            name="Restaurant One", slug="restaurant-one", kind=Organization.Kind.RESTAURANT
        )
        self.ngo_org = Organization.objects.create(
            name="Community Kitchen One", slug="community-kitchen-one", kind=Organization.Kind.NGO
        )
        self.restaurant_user = User.objects.create_user(
            username="restaurant-one-user", password="Safe-test-pass-1", organization=self.restaurant_org
        )
        self.ngo_user = User.objects.create_user(
            username="ngo-one-user", password="Safe-test-pass-2", organization=self.ngo_org
        )
        self.category = FoodCategory.objects.first() or FoodCategory.objects.create(
            name="Test Produce", slug="test-produce", default_alert_days=2
        )
        today = timezone.localdate()
        self.item = InventoryItem.objects.create(
            organization=self.restaurant_org,
            name="Test Tomatoes",
            sku="TOM-TEST-001",
            category=self.category,
            quantity=Decimal("10.000"),
            unit=InventoryItem.Unit.KG,
            reorder_level=Decimal("1.000"),
            received_date=today,
            expiry_date=today + timedelta(days=4),
            created_by=self.restaurant_user,
        )

    def test_ngo_can_request_offer_and_donor_can_complete(self):
        listing = SurplusListing.objects.create(
            organization=self.restaurant_org,
            item=self.item,
            quantity=Decimal("3.000"),
            pickup_location="Front desk",
            note="Sealed crates",
            created_by=self.restaurant_user,
        )
        self.client.force_login(self.ngo_user)
        response = self.client.post(reverse("ngo_request_surplus", args=[listing.pk]))
        self.assertRedirects(response, reverse("ngo_dashboard"))
        listing.refresh_from_db()
        self.assertEqual(listing.status, SurplusListing.Status.REQUESTED)
        self.assertEqual(listing.recipient_organization, self.ngo_org)

        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("surplus_accept", args=[listing.pk]))
        self.assertRedirects(response, reverse("surplus_management"))
        listing.refresh_from_db()
        self.assertEqual(listing.status, SurplusListing.Status.ACCEPTED)

        response = self.client.post(reverse("surplus_complete", args=[listing.pk]))
        self.assertRedirects(response, reverse("surplus_management"))
        listing.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(listing.status, SurplusListing.Status.COMPLETED)
        self.assertEqual(self.item.quantity, Decimal("7.000"))
        self.assertTrue(InventoryTransaction.objects.filter(item=self.item, kind=InventoryTransaction.Kind.DONATED).exists())
        self.assertTrue(SurplusDonationLog.objects.filter(item=self.item, quantity=Decimal("3.000"), status=SurplusDonationLog.Status.DONATED).exists())

    def test_ngo_cannot_open_restaurant_inventory(self):
        self.client.force_login(self.ngo_user)
        response = self.client.get(reverse("inventory_list"))
        self.assertRedirects(response, reverse("ngo_dashboard"))

    def test_restaurant_cannot_open_ngo_board(self):
        self.client.force_login(self.restaurant_user)
        response = self.client.get(reverse("ngo_dashboard"))
        self.assertRedirects(response, reverse("dashboard"))


    def test_matching_ranks_by_food_quantity_and_proximity_with_reasons(self):
        self.ngo_org.latitude = Decimal("30.316500")
        self.ngo_org.longitude = Decimal("78.032200")
        self.ngo_org.save(update_fields=["latitude", "longitude"])
        self.restaurant_org.latitude = Decimal("30.320000")
        self.restaurant_org.longitude = Decimal("78.040000")
        self.restaurant_org.save(update_fields=["latitude", "longitude"])
        self.item.name = "Fresh Tomatoes"
        self.item.save(update_fields=["name"])
        need = NGOFoodRequirement.objects.create(
            organization=self.ngo_org,
            food_keywords="tomato, tomatoes",
            min_quantity=Decimal("2.000"),
            max_quantity=Decimal("5.000"),
            unit=InventoryItem.Unit.KG,
            radius_km=25,
            priority=1,
        )
        listing = SurplusListing.objects.create(
            organization=self.restaurant_org,
            item=self.item,
            quantity=Decimal("3.000"),
            pickup_location="Restaurant loading bay",
            created_by=self.restaurant_user,
        )
        result = score_listing_for_ngo(listing, self.ngo_org, [need])
        self.assertIsNotNone(result)
        self.assertGreaterEqual(result["score"], 80)
        self.assertIsNotNone(result["distance_km"])
        self.assertTrue(any("Food matches" in reason for reason in result["reasons"]))
        self.assertTrue(any("within your" in reason for reason in result["reasons"]))
        self.assertGreater(haversine_km(30.3165, 78.0322, 30.3200, 78.0400), 0)

    def test_ngo_can_edit_only_its_own_food_requirement(self):
        requirement = NGOFoodRequirement.objects.create(
            organization=self.ngo_org,
            food_keywords="rice",
            min_quantity=Decimal("2.000"),
            max_quantity=Decimal("10.000"),
            unit=InventoryItem.Unit.KG,
            radius_km=20,
            priority=2,
        )
        self.client.force_login(self.ngo_user)
        response = self.client.post(reverse("ngo_requirement_update", args=[requirement.pk]), {
            "food_keywords": "rice, vegetables",
            "min_quantity": "3.000",
            "max_quantity": "12.000",
            "unit": InventoryItem.Unit.KG,
            "radius_km": "35",
            "priority": "1",
            "notes": "Fresh produce preferred",
            "is_active": "on",
        })
        self.assertRedirects(response, reverse("ngo_requirements"))
        requirement.refresh_from_db()
        self.assertEqual(requirement.food_keywords, "rice, vegetables")
        self.assertEqual(requirement.radius_km, 35)
        self.assertEqual(requirement.priority, 1)

    def test_pickup_must_fit_published_availability_window(self):
        window_start = timezone.localtime(timezone.now() + timedelta(days=3)).replace(minute=0, second=0, microsecond=0)
        window_end = window_start + timedelta(hours=5)
        listing = SurplusListing.objects.create(
            organization=self.restaurant_org,
            item=self.item,
            quantity=Decimal("2.000"),
            pickup_location="Restaurant loading bay",
            available_from=window_start,
            available_until=window_end,
            created_by=self.restaurant_user,
        )
        self.client.force_login(self.ngo_user)
        self.client.post(reverse("ngo_request_surplus", args=[listing.pk]))
        self.client.force_login(self.restaurant_user)
        self.client.post(reverse("surplus_accept", args=[listing.pk]))

        outside_start = window_start - timedelta(hours=1)
        outside_end = outside_start + timedelta(minutes=30)
        response = self.client.post(reverse("pickup_schedule", args=[listing.pk]), {
            "starts_at": outside_start.strftime("%Y-%m-%dT%H:%M"),
            "ends_at": outside_end.strftime("%Y-%m-%dT%H:%M"),
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PickupAppointment.objects.filter(listing=listing).exists())
        self.assertIn("availability window", str(response.context["form"].errors).lower())

        valid_start = window_start + timedelta(hours=1)
        valid_end = valid_start + timedelta(minutes=45)
        response = self.client.post(reverse("pickup_schedule", args=[listing.pk]), {
            "starts_at": valid_start.strftime("%Y-%m-%dT%H:%M"),
            "ends_at": valid_end.strftime("%Y-%m-%dT%H:%M"),
        })
        self.assertRedirects(response, reverse("pickup_calendar"))
        self.assertTrue(PickupAppointment.objects.filter(listing=listing).exists())

    def test_pickup_is_proposed_confirmed_and_completed_with_notifications(self):
        listing = SurplusListing.objects.create(
            organization=self.restaurant_org,
            item=self.item,
            quantity=Decimal("3.000"),
            pickup_location="Restaurant loading bay",
            created_by=self.restaurant_user,
        )
        self.client.force_login(self.ngo_user)
        self.client.post(reverse("ngo_request_surplus", args=[listing.pk]))
        self.client.force_login(self.restaurant_user)
        self.client.post(reverse("surplus_accept", args=[listing.pk]))

        starts = (timezone.localtime(timezone.now()) + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
        ends = starts + timedelta(hours=1)
        response = self.client.post(reverse("pickup_schedule", args=[listing.pk]), {
            "starts_at": starts.strftime("%Y-%m-%dT%H:%M"),
            "ends_at": ends.strftime("%Y-%m-%dT%H:%M"),
            "note": "Use the loading bay entrance",
        })
        self.assertRedirects(response, reverse("pickup_calendar"))
        appointment = PickupAppointment.objects.get(listing=listing)
        self.assertEqual(appointment.status, PickupAppointment.Status.PROPOSED)
        self.assertEqual(appointment.proposed_by, self.restaurant_user)
        self.assertTrue(PickupScheduleEvent.objects.filter(appointment=appointment, action="proposed").exists())
        self.assertTrue(PlatformNotification.objects.filter(user=self.ngo_user, kind="pickup_proposed").exists())

        self.client.force_login(self.ngo_user)
        response = self.client.post(reverse("pickup_confirm", args=[appointment.pk]))
        self.assertRedirects(response, reverse("pickup_calendar"))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, PickupAppointment.Status.CONFIRMED)
        self.assertEqual(appointment.confirmed_by, self.ngo_user)
        self.assertTrue(PlatformNotification.objects.filter(user=self.restaurant_user, kind="pickup_confirmed").exists())
        self.assertTrue(PlatformNotification.objects.filter(user=self.ngo_user, kind="pickup_confirmed").exists())

        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("surplus_complete", args=[listing.pk]))
        self.assertRedirects(response, reverse("surplus_management"))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, PickupAppointment.Status.COMPLETED)
        self.assertTrue(PickupScheduleEvent.objects.filter(appointment=appointment, action="completed").exists())
        self.assertTrue(PlatformNotification.objects.filter(user=self.ngo_user, kind="donation_completed").exists())
        self.assertTrue(PlatformNotification.objects.filter(user=self.restaurant_user, kind="donation_completed").exists())


class DonationFeedbackTests(SurplusExchangeTests):
    def make_completed_listing(self):
        listing = SurplusListing.objects.create(
            organization=self.restaurant_org,
            item=self.item,
            quantity=Decimal("2.000"),
            pickup_location="Front desk",
            recipient_organization=self.ngo_org,
            status=SurplusListing.Status.COMPLETED,
            completed_at=timezone.now(),
            created_by=self.restaurant_user,
        )
        return listing

    def test_recipient_ngo_can_submit_one_feedback_after_completion(self):
        listing = self.make_completed_listing()
        self.client.force_login(self.ngo_user)
        response = self.client.post(reverse("donation_feedback_create", args=[listing.pk]), {
            "food_condition_rating": "5",
            "taste_rating": "5",
            "packaging_rating": "4",
            "pickup_experience_rating": "5",
            "overall_rating": "5",
            "would_recommend": "on",
            "needs_follow_up": "",
            "comment": "Food arrived in good condition and was packed safely.",
        })
        self.assertRedirects(response, reverse("ngo_dashboard"))
        feedback = listing.feedback
        self.assertEqual(feedback.moderation_status, "pending")
        self.assertEqual(feedback.recipient_organization, self.ngo_org)
        self.assertEqual(feedback.donor_organization, self.restaurant_org)
        self.assertEqual(feedback.overall_rating, 5)

        response = self.client.post(reverse("donation_feedback_create", args=[listing.pk]), {
            "food_condition_rating": "5", "taste_rating": "5", "packaging_rating": "5",
            "pickup_experience_rating": "5", "overall_rating": "5",
            "would_recommend": "on", "comment": "Duplicate review",
        })
        self.assertRedirects(response, reverse("ngo_dashboard"))
        self.assertEqual(listing.feedback.comment, "Food arrived in good condition and was packed safely.")

    def test_feedback_cannot_be_submitted_before_donation_is_completed(self):
        listing = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item,
            quantity=Decimal("2.000"), pickup_location="Front desk",
            recipient_organization=self.ngo_org, status=SurplusListing.Status.ACCEPTED,
            created_by=self.restaurant_user,
        )
        self.client.force_login(self.ngo_user)
        response = self.client.get(reverse("donation_feedback_create", args=[listing.pk]))
        self.assertEqual(response.status_code, 404)

    def test_other_ngo_cannot_review_another_organizations_received_donation(self):
        listing = self.make_completed_listing()
        other_org = Organization.objects.create(
            name="Other NGO", slug="other-ngo-feedback", kind=Organization.Kind.NGO
        )
        other_user = User.objects.create_user(
            username="other-ngo-feedback-user", password="Safe-test-pass-3", organization=other_org
        )
        self.client.force_login(other_user)
        response = self.client.get(reverse("donation_feedback_create", args=[listing.pk]))
        self.assertEqual(response.status_code, 404)


class PurchaseCommitmentTests(SurplusExchangeTests):
    def test_purchase_commitment_receive_adds_stock_and_records_transaction(self):
        commitment = PurchaseCommitment.objects.create(
            organization=self.restaurant_org, item=self.item,
            quantity=Decimal("4.000"), expected_delivery_date=timezone.localdate(),
            reference="PO-TEST-004", created_by=self.restaurant_user,
        )
        before = self.item.quantity
        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("purchase_commitment_receive", args=[commitment.pk]))
        self.assertRedirects(response, reverse("purchase_commitments"))
        self.item.refresh_from_db()
        commitment.refresh_from_db()
        self.assertEqual(self.item.quantity, before + Decimal("4.000"))
        self.assertEqual(commitment.status, PurchaseCommitment.Status.RECEIVED)
        self.assertTrue(InventoryTransaction.objects.filter(
            item=self.item, kind=InventoryTransaction.Kind.RECEIVED,
            quantity_delta=Decimal("4.000"),
        ).exists())
        self.assertTrue(HistoricalRecord.objects.filter(
            organization=self.restaurant_org, item=self.item,
            record_type=HistoricalRecord.RecordType.PURCHASE,
            reference=f"PURCHASE-COMMITMENT-{commitment.pk}",
            quantity=Decimal("4.000"),
        ).exists())

    def test_receipt_over_storage_capacity_does_not_change_stock(self):
        self.item.storage_capacity = Decimal("12.000")
        self.item.save(update_fields=["storage_capacity", "updated_at"])
        commitment = PurchaseCommitment.objects.create(
            organization=self.restaurant_org, item=self.item,
            quantity=Decimal("4.000"), expected_delivery_date=timezone.localdate(),
            created_by=self.restaurant_user,
        )
        before = self.item.quantity
        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("purchase_commitment_receive", args=[commitment.pk]))
        self.assertRedirects(response, reverse("purchase_commitments"))
        self.item.refresh_from_db()
        commitment.refresh_from_db()
        self.assertEqual(self.item.quantity, before)
        self.assertEqual(commitment.status, PurchaseCommitment.Status.PENDING)
        self.assertFalse(HistoricalRecord.objects.filter(reference=f"PURCHASE-COMMITMENT-{commitment.pk}").exists())

    def test_cancelled_commitment_does_not_change_stock(self):
        commitment = PurchaseCommitment.objects.create(
            organization=self.restaurant_org, item=self.item,
            quantity=Decimal("4.000"), expected_delivery_date=timezone.localdate() + timedelta(days=2),
            created_by=self.restaurant_user,
        )
        before = self.item.quantity
        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("purchase_commitment_cancel", args=[commitment.pk]))
        self.assertRedirects(response, reverse("purchase_commitments"))
        self.item.refresh_from_db()
        commitment.refresh_from_db()
        self.assertEqual(self.item.quantity, before)
        self.assertEqual(commitment.status, PurchaseCommitment.Status.CANCELLED)


class DonorQualityDiscoveryTests(SurplusExchangeTests):
    def test_ngo_sees_only_published_verified_donor_rating_on_offer(self):
        completed = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item, quantity=Decimal("1.000"),
            pickup_location="Front desk", recipient_organization=self.ngo_org,
            status=SurplusListing.Status.COMPLETED, completed_at=timezone.now(),
            created_by=self.restaurant_user,
        )
        DonationFeedback.objects.create(
            listing=completed, donor_organization=self.restaurant_org,
            recipient_organization=self.ngo_org, submitted_by=self.ngo_user,
            food_condition_rating=5, taste_rating=5, packaging_rating=4, pickup_experience_rating=5,
            overall_rating=5, would_recommend=True,
            moderation_status=DonationFeedback.ModerationStatus.PUBLISHED,
        )
        available = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item, quantity=Decimal("2.000"),
            pickup_location="Front desk", created_by=self.restaurant_user,
            status=SurplusListing.Status.AVAILABLE,
        )
        self.client.force_login(self.ngo_user)
        response = self.client.get(reverse("ngo_dashboard"))
        self.assertEqual(response.status_code, 200)
        offer = response.context["available_listings"].get(pk=available.pk)
        self.assertEqual(offer.donor_review_count, 1)
        self.assertEqual(offer.donor_rating, Decimal("5"))

    def test_donor_quality_is_visible_on_open_requests_and_completed_donations(self):
        completed = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item, quantity=Decimal("1.000"),
            pickup_location="Front desk", recipient_organization=self.ngo_org,
            status=SurplusListing.Status.COMPLETED, completed_at=timezone.now(),
            created_by=self.restaurant_user,
        )
        DonationFeedback.objects.create(
            listing=completed, donor_organization=self.restaurant_org,
            recipient_organization=self.ngo_org, submitted_by=self.ngo_user,
            food_condition_rating=5, taste_rating=4, packaging_rating=5,
            pickup_experience_rating=4, overall_rating=5,
            moderation_status=DonationFeedback.ModerationStatus.PUBLISHED,
        )
        requested = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item, quantity=Decimal("1.000"),
            pickup_location="Front desk", recipient_organization=self.ngo_org,
            status=SurplusListing.Status.REQUESTED, requested_at=timezone.now(),
            created_by=self.restaurant_user,
        )
        self.client.force_login(self.ngo_user)
        response = self.client.get(reverse("ngo_dashboard"))
        self.assertEqual(response.status_code, 200)
        request_row = response.context["my_requests"].get(pk=requested.pk)
        completed_row = next(row for row in response.context["my_completed"] if row.pk == completed.pk)
        self.assertEqual(request_row.donor_review_count, 1)
        self.assertEqual(request_row.donor_rating, Decimal("5"))
        self.assertEqual(completed_row.donor_review_count, 1)
        self.assertEqual(completed_row.donor_rating, Decimal("5"))

    def test_pending_feedback_is_not_used_as_public_donor_rating(self):
        completed = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item, quantity=Decimal("1.000"),
            pickup_location="Front desk", recipient_organization=self.ngo_org,
            status=SurplusListing.Status.COMPLETED, completed_at=timezone.now(),
            created_by=self.restaurant_user,
        )
        DonationFeedback.objects.create(
            listing=completed, donor_organization=self.restaurant_org,
            recipient_organization=self.ngo_org, submitted_by=self.ngo_user,
            food_condition_rating=2, taste_rating=2, packaging_rating=2, pickup_experience_rating=2,
            overall_rating=2, moderation_status=DonationFeedback.ModerationStatus.PENDING,
        )
        available = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item, quantity=Decimal("2.000"),
            pickup_location="Front desk", created_by=self.restaurant_user,
            status=SurplusListing.Status.AVAILABLE,
        )
        self.client.force_login(self.ngo_user)
        response = self.client.get(reverse("ngo_dashboard"))
        offer = response.context["available_listings"].get(pk=available.pk)
        self.assertEqual(offer.donor_review_count, 0)
        self.assertIsNone(offer.donor_rating)

    def test_superuser_can_publish_feedback_for_donor_quality_discovery(self):
        completed = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item, quantity=Decimal("1.000"),
            pickup_location="Front desk", recipient_organization=self.ngo_org,
            status=SurplusListing.Status.COMPLETED, completed_at=timezone.now(),
            created_by=self.restaurant_user,
        )
        review = DonationFeedback.objects.create(
            listing=completed, donor_organization=self.restaurant_org,
            recipient_organization=self.ngo_org, submitted_by=self.ngo_user,
            food_condition_rating=5, taste_rating=4, packaging_rating=5,
            pickup_experience_rating=4, overall_rating=5,
            moderation_status=DonationFeedback.ModerationStatus.PENDING,
        )
        admin_user = User.objects.create_superuser(
            username="platform-admin", email="admin@example.test", password="Safe-admin-pass-4"
        )
        self.client.force_login(admin_user)
        response = self.client.post(reverse("moderate_donation_feedback", args=[review.pk]), {
            "action": "publish", "moderation_note": "Verified completed handoff",
        })
        self.assertRedirects(response, reverse("admin_console"))
        review.refresh_from_db()
        self.assertEqual(review.moderation_status, DonationFeedback.ModerationStatus.PUBLISHED)
        self.assertEqual(review.moderated_by, admin_user)
        self.assertTrue(review.moderated_at)

    def test_only_superuser_can_moderate_donation_feedback(self):
        completed = SurplusListing.objects.create(
            organization=self.restaurant_org, item=self.item, quantity=Decimal("1.000"),
            pickup_location="Front desk", recipient_organization=self.ngo_org,
            status=SurplusListing.Status.COMPLETED, completed_at=timezone.now(),
            created_by=self.restaurant_user,
        )
        review = DonationFeedback.objects.create(
            listing=completed, donor_organization=self.restaurant_org,
            recipient_organization=self.ngo_org, submitted_by=self.ngo_user,
            food_condition_rating=4, taste_rating=4, packaging_rating=4, pickup_experience_rating=4,
            overall_rating=4, moderation_status=DonationFeedback.ModerationStatus.PENDING,
        )
        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("moderate_donation_feedback", args=[review.pk]), {"action": "publish"})
        self.assertEqual(response.status_code, 403)
        review.refresh_from_db()
        self.assertEqual(review.moderation_status, DonationFeedback.ModerationStatus.PENDING)


class StockWasteHistoryTests(SurplusExchangeTests):
    def test_recording_waste_updates_stock_ledger_and_historical_data(self):
        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("stock_adjustment", args=[self.item.pk]), {
            "action": "wasted", "quantity": "1.500", "note": "Spoiled before use",
        })
        self.assertRedirects(response, reverse("inventory_list"))
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("8.500"))
        event = HistoricalRecord.objects.get(
            organization=self.restaurant_org, item=self.item,
            record_type=HistoricalRecord.RecordType.WASTE,
        )
        self.assertEqual(event.quantity, Decimal("1.500"))
        self.assertIn("Spoiled", event.waste_reason)

    def test_manual_stock_receipt_creates_historical_purchase_event(self):
        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("stock_adjustment", args=[self.item.pk]), {
            "action": "received", "quantity": "2.000", "note": "Supplier delivery",
        })
        self.assertRedirects(response, reverse("inventory_list"))
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("12.000"))
        self.assertTrue(HistoricalRecord.objects.filter(
            organization=self.restaurant_org, item=self.item,
            record_type=HistoricalRecord.RecordType.PURCHASE, quantity=Decimal("2.000"),
        ).exists())

    def test_used_stock_is_not_assumed_to_be_a_pos_sale(self):
        self.client.force_login(self.restaurant_user)
        response = self.client.post(reverse("stock_adjustment", args=[self.item.pk]), {
            "action": "used", "quantity": "1.000", "note": "Kitchen preparation",
        })
        self.assertRedirects(response, reverse("inventory_list"))
        self.assertFalse(HistoricalRecord.objects.filter(
            organization=self.restaurant_org, item=self.item,
            record_type=HistoricalRecord.RecordType.SALE,
        ).exists())


class PurchaseCommitmentValidationTests(SurplusExchangeTests):
    def test_expired_inventory_lot_cannot_receive_new_purchase_commitment(self):
        from django.core.exceptions import ValidationError
        self.item.expiry_date = timezone.localdate() - timedelta(days=1)
        self.item.save(update_fields=["expiry_date", "updated_at"])
        commitment = PurchaseCommitment(
            organization=self.restaurant_org, item=self.item,
            quantity=Decimal("2.000"), expected_delivery_date=timezone.localdate(),
            created_by=self.restaurant_user,
        )
        with self.assertRaises(ValidationError):
            commitment.full_clean()

    def test_delivery_date_after_item_expiry_is_rejected(self):
        from django.core.exceptions import ValidationError
        self.item.expiry_date = timezone.localdate() + timedelta(days=2)
        self.item.save(update_fields=["expiry_date", "updated_at"])
        commitment = PurchaseCommitment(
            organization=self.restaurant_org, item=self.item,
            quantity=Decimal("2.000"), expected_delivery_date=timezone.localdate() + timedelta(days=5),
            created_by=self.restaurant_user,
        )
        with self.assertRaises(ValidationError):
            commitment.full_clean()

