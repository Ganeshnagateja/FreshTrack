from .models import NGOFoodRequirement, PickupAppointment, PickupScheduleEvent, PlatformNotification
from django.contrib import admin
from .models import (DemandForecast, DonationFeedback, ExpiryAlert, FoodCategory, ForecastRun, HistoricalRecord, InventoryItem, InventoryTransaction, OrganizationAPIKey, PurchaseCommitment, ReorderRecommendation, SurplusDonationLog, SurplusListing, WasteRiskAssessment)


@admin.register(FoodCategory)
class FoodCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "perishability", "default_alert_days", "default_storage_temperature")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "category", "quantity", "unit", "expiry_date", "status")
    list_filter = ("organization", "category", "status", "expiry_date")
    search_fields = ("name", "sku", "barcode")
    readonly_fields = ("created_at", "updated_at")


@admin.register(InventoryTransaction)
class InventoryTransactionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "organization", "item", "kind", "quantity_delta", "quantity_after", "actor")
    list_filter = ("organization", "kind", "created_at")
    search_fields = ("item__name", "note")
    readonly_fields = ("created_at",)


@admin.register(OrganizationAPIKey)
class OrganizationAPIKeyAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "prefix", "created_at", "last_used_at", "revoked_at")
    readonly_fields = ("prefix", "key_digest", "created_at", "last_used_at")

    def has_add_permission(self, request):
        # Keys must be issued through the UI so a raw secret is shown exactly once.
        return False


@admin.register(ExpiryAlert)
class ExpiryAlertAdmin(admin.ModelAdmin):
    list_display = ("organization", "item", "alert_date", "kind", "created_at")
    list_filter = ("organization", "kind", "alert_date")


@admin.register(SurplusDonationLog)
class SurplusDonationLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "organization", "item", "quantity", "status", "recorded_by")
    list_filter = ("organization", "status", "created_at")
    search_fields = ("item__name", "note")
    readonly_fields = ("created_at", "updated_at")


@admin.register(HistoricalRecord)
class HistoricalRecordAdmin(admin.ModelAdmin):
    list_display = ("record_date", "organization", "record_type", "item", "quantity", "unit", "source", "reference")
    list_filter = ("organization", "record_type", "source", "record_date")
    search_fields = ("item__name", "item__sku", "reference", "notes", "waste_reason")
    readonly_fields = ("created_at",)
    date_hierarchy = "record_date"


@admin.register(ForecastRun)
class ForecastRunAdmin(admin.ModelAdmin):
    list_display = ("created_at", "organization", "item", "model_name", "model_version", "horizon_days", "data_origin")
    list_filter = ("organization", "model_name", "data_origin", "created_at")
    search_fields = ("item__name", "item__sku", "model_version")
    readonly_fields = ("created_at", "validation_metrics")


@admin.register(DemandForecast)
class DemandForecastAdmin(admin.ModelAdmin):
    list_display = ("forecast_date", "item", "run", "predicted_quantity", "lower_quantity", "upper_quantity", "unit")
    list_filter = ("unit", "forecast_date")
    search_fields = ("item__name", "item__sku")


@admin.register(WasteRiskAssessment)
class WasteRiskAssessmentAdmin(admin.ModelAdmin):
    list_display = ("created_at", "item", "assessable", "risk_level", "risk_score", "days_until_expiry", "projected_surplus_quantity")
    list_filter = ("assessable", "risk_level", "created_at")
    search_fields = ("item__name", "item__sku")
    readonly_fields = ("created_at", "reason_codes", "method_note")


@admin.register(ReorderRecommendation)
class ReorderRecommendationAdmin(admin.ModelAdmin):
    list_display = ("created_at", "item", "current_stock", "forecast_demand", "suggested_quantity", "capacity_limited")
    list_filter = ("capacity_limited", "created_at")
    search_fields = ("item__name", "item__sku")
    readonly_fields = ("created_at", "warnings", "method_note")


@admin.register(SurplusListing)
class SurplusListingAdmin(admin.ModelAdmin):
    list_display = ("created_at", "organization", "item", "quantity", "recipient_organization", "status", "available_from", "available_until")
    list_filter = ("organization", "status", "created_at")
    search_fields = ("item__name", "organization__name", "recipient_organization__name", "pickup_location")
    readonly_fields = ("created_at", "updated_at", "requested_at", "accepted_at", "completed_at")


@admin.register(PurchaseCommitment)
class PurchaseCommitmentAdmin(admin.ModelAdmin):
    list_display = ("expected_delivery_date", "organization", "item", "quantity", "status", "reference")
    list_filter = ("organization", "status", "expected_delivery_date")
    search_fields = ("item__name", "item__sku", "reference", "note")
    readonly_fields = ("created_at", "updated_at", "received_at")


@admin.register(DonationFeedback)
class DonationFeedbackAdmin(admin.ModelAdmin):
    list_display = ("created_at", "donor_organization", "recipient_organization", "listing", "overall_rating", "taste_rating", "moderation_status", "needs_follow_up")
    list_filter = ("moderation_status", "needs_follow_up", "created_at")
    search_fields = ("donor_organization__name", "recipient_organization__name", "listing__item__name", "comment")
    readonly_fields = ("created_at", "updated_at", "moderated_at")


@admin.register(NGOFoodRequirement)
class NGOFoodRequirementAdmin(admin.ModelAdmin):
    list_display = ("organization", "category", "food_keywords", "min_quantity", "max_quantity", "unit", "radius_km", "priority", "is_active")
    list_filter = ("organization", "is_active", "priority", "unit")
    search_fields = ("organization__name", "food_keywords", "category__name")


@admin.register(PickupAppointment)
class PickupAppointmentAdmin(admin.ModelAdmin):
    list_display = ("starts_at", "listing", "donor_organization", "recipient_organization", "status", "proposed_by", "confirmed_by")
    list_filter = ("status", "starts_at")
    search_fields = ("listing__item__name", "donor_organization__name", "recipient_organization__name")
    readonly_fields = ("created_at", "updated_at", "confirmed_at")


@admin.register(PickupScheduleEvent)
class PickupScheduleEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "appointment", "actor", "action", "starts_at", "ends_at")
    list_filter = ("action", "created_at")
    readonly_fields = ("created_at",)


@admin.register(PlatformNotification)
class PlatformNotificationAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "organization", "kind", "title", "read_at")
    list_filter = ("kind", "read_at", "created_at")
    search_fields = ("user__username", "title", "message", "organization__name")
    readonly_fields = ("created_at",)
