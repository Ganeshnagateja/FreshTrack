import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Organization


class FoodCategory(models.Model):
    class Perishability(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)
    perishability = models.CharField(max_length=10, choices=Perishability.choices, default=Perishability.MEDIUM)
    storage_guidance = models.CharField(max_length=220, blank=True)
    default_alert_days = models.PositiveSmallIntegerField(default=3)
    default_storage_temperature = models.CharField(max_length=40, blank=True)
    icon = models.CharField(max_length=12, default="◈")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "food categories"

    def __str__(self):
        return self.name


class InventoryItem(models.Model):
    class Unit(models.TextChoices):
        KG = "kg", "Kilograms (kg)"
        G = "g", "Grams (g)"
        L = "L", "Litres (L)"
        ML = "ml", "Millilitres (ml)"
        PCS = "pcs", "Pieces"
        BOX = "box", "Boxes"
        PACK = "pack", "Packs"

    class Status(models.TextChoices):
        ACTIVE = "active", "In stock"
        DEPLETED = "depleted", "Out of stock"
        DISCARDED = "discarded", "Discarded / archived"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="inventory_items")
    name = models.CharField(max_length=160)
    sku = models.CharField(max_length=80, blank=True, default="")
    barcode = models.CharField(max_length=100, blank=True, default="")
    category = models.ForeignKey(FoodCategory, on_delete=models.PROTECT, related_name="inventory_items")
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    unit = models.CharField(max_length=8, choices=Unit.choices, default=Unit.KG)
    reorder_level = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    # Inputs used by deterministic reorder recommendations; all quantities use item.unit.
    safety_stock_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    storage_capacity = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True, help_text="Optional maximum on-hand quantity in the configured unit.")
    lead_time_days = models.PositiveSmallIntegerField(default=2, help_text="Typical delivery lead time in days.")
    received_date = models.DateField(default=timezone.localdate)
    expiry_date = models.DateField(null=True, blank=True)
    alert_days = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Optional override for your category's default alert window.")
    storage_location = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_inventory_items")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["expiry_date", "name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "sku"], condition=~Q(sku=""), name="uniq_org_sku_when_present"),
            models.UniqueConstraint(fields=["organization", "barcode"], condition=~Q(barcode=""), name="uniq_org_barcode_when_present"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="inventory_quantity_nonnegative"),
            models.CheckConstraint(condition=Q(reorder_level__gte=0), name="inventory_reorder_nonnegative"),
            models.CheckConstraint(condition=Q(safety_stock_quantity__gte=0), name="inv_safety_stock_nonneg"),
            models.CheckConstraint(condition=Q(storage_capacity__isnull=True) | Q(storage_capacity__gte=0), name="inv_capacity_nonneg"),
            models.CheckConstraint(condition=Q(lead_time_days__lte=90), name="inv_lead_time_max_90"),
        ]
        indexes = [
            models.Index(fields=["organization", "status", "expiry_date"], name="inv_org_status_exp_idx"),
            models.Index(fields=["organization", "name"], name="inv_org_name_idx"),
        ]

    def __str__(self):
        return self.name

    @property
    def effective_alert_days(self):
        return self.alert_days if self.alert_days is not None else self.category.default_alert_days

    @property
    def days_until_expiry(self):
        if not self.expiry_date:
            return None
        return (self.expiry_date - timezone.localdate()).days

    @property
    def expiry_state(self):
        if self.status == self.Status.DISCARDED:
            return "discarded"
        if self.status == self.Status.DEPLETED:
            return "depleted"
        if not self.expiry_date:
            return "no-date"
        days = self.days_until_expiry
        if days < 0:
            return "expired"
        if days <= self.effective_alert_days:
            return "expiring"
        return "fresh"

    @property
    def is_low_stock(self):
        return self.status != self.Status.DISCARDED and self.quantity <= self.reorder_level


class InventoryTransaction(models.Model):
    class Kind(models.TextChoices):
        CREATED = "created", "Item created"
        RECEIVED = "received", "Stock received"
        USED = "used", "Stock used"
        WASTED = "wasted", "Marked as waste"
        ADJUSTED = "adjusted", "Stock adjusted"
        IMPORTED = "imported", "Imported from CSV"
        DISCARDED = "discarded", "Item archived"
        DONATED = "donated", "Donated through surplus exchange"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="inventory_transactions")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="transactions")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="inventory_transactions")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    quantity_delta = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    quantity_after = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "-created_at"], name="inv_tx_org_created_idx")]

    def __str__(self):
        return f"{self.get_kind_display()} — {self.item.name}"


class OrganizationAPIKey(models.Model):
    """An API key is stored only as a SHA-256 digest; the raw key is shown once."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="api_keys")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inventory_api_keys")
    name = models.CharField(max_length=80)
    prefix = models.CharField(max_length=12, db_index=True)
    key_digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @staticmethod
    def digest(raw_key):
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    @classmethod
    def issue(cls, *, organization, user, name):
        raw_key = "ft_live_" + secrets.token_urlsafe(36)
        key = cls.objects.create(
            organization=organization,
            user=user,
            name=name,
            prefix=raw_key[:12],
            key_digest=cls.digest(raw_key),
        )
        return key, raw_key

    def revoke(self):
        self.revoked_at = timezone.now()
        self.save(update_fields=["revoked_at"])

    @property
    def is_active(self):
        return self.revoked_at is None

    def __str__(self):
        return f"{self.name} ({self.prefix}…)"


class ExpiryAlert(models.Model):
    class Kind(models.TextChoices):
        EXPIRING = "expiring", "Expiring soon"
        EXPIRED = "expired", "Expired"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="expiry_alerts")
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="expiry_alerts")
    alert_date = models.DateField(default=timezone.localdate)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "alert_date", "kind"], name="uniq_item_expiry_alert_day_kind")]
        ordering = ["-created_at"]


class SurplusDonationLog(models.Model):
    """Minimal, tenant-scoped record to support the later redistribution module.

    This lightweight model preserves tenant-scoped surplus records for potential
    later redistribution workflows; it does not implement marketplace automation.
    """
    class Status(models.TextChoices):
        IDENTIFIED = "identified", "Surplus identified"
        DONATED = "donated", "Donated"
        CANCELLED = "cancelled", "Cancelled"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="surplus_donation_logs")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="surplus_donation_logs")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.IDENTIFIED)
    note = models.CharField(max_length=240, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="surplus_donation_logs")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="surplus_log_quantity_positive")]
        indexes = [models.Index(fields=["organization", "status", "-created_at"], name="surplus_org_status_idx")]

    def __str__(self):
        return f"Surplus log — {self.item.name} ({self.quantity} {self.item.unit})"


class SurplusListing(models.Model):
    """Cross-workspace food surplus offer managed by a restaurant and requested by an NGO."""

    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        REQUESTED = "requested", "Pickup requested"
        ACCEPTED = "accepted", "Pickup accepted"
        COMPLETED = "completed", "Donation completed"
        CANCELLED = "cancelled", "Cancelled"

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="surplus_listings",
        help_text="Restaurant / donor workspace.",
    )
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="surplus_listings")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    pickup_location = models.CharField(max_length=220)
    pickup_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    pickup_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    available_from = models.DateTimeField(null=True, blank=True, help_text="Blank means the offer is available immediately.")
    available_until = models.DateTimeField(null=True, blank=True)
    recipient_organization = models.ForeignKey(
        Organization, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="received_surplus_listings",
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.AVAILABLE)
    note = models.CharField(max_length=240, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="created_surplus_listings",
    )
    requested_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["available_until", "-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="surplus_listing_quantity_positive"),
        ]
        indexes = [
            models.Index(fields=["status", "available_until"], name="surplus_listing_status_idx"),
            models.Index(fields=["status", "available_from", "available_until"], name="surplus_window_idx"),
            models.Index(fields=["organization", "status"], name="surplus_listing_org_status_idx"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        errors = {}
        if self.organization_id and self.organization.kind != Organization.Kind.RESTAURANT:
            errors["organization"] = "Only a restaurant or food-business workspace can publish surplus offers."
        if self.item_id and self.organization_id and self.item.organization_id != self.organization_id:
            errors["item"] = "The listed item must belong to the donor workspace."
        if self.recipient_organization_id and self.recipient_organization.kind != Organization.Kind.NGO:
            errors["recipient_organization"] = "The recipient must be an NGO or community-kitchen workspace."
        if self.status in {self.Status.REQUESTED, self.Status.ACCEPTED, self.Status.COMPLETED} and not self.recipient_organization_id:
            errors["recipient_organization"] = "A recipient NGO is required for requested, accepted, or completed listings."
        if bool(self.pickup_latitude is not None) != bool(self.pickup_longitude is not None):
            errors["pickup_latitude"] = "Enter both pickup coordinates, or leave both blank."
            errors["pickup_longitude"] = "Enter both pickup coordinates, or leave both blank."
        if self.pickup_latitude is not None and not -90 <= self.pickup_latitude <= 90:
            errors["pickup_latitude"] = "Latitude must be between -90 and 90."
        if self.pickup_longitude is not None and not -180 <= self.pickup_longitude <= 180:
            errors["pickup_longitude"] = "Longitude must be between -180 and 180."
        if self.available_from and self.available_until and self.available_until <= self.available_from:
            errors["available_until"] = "Availability end must be after the start time."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.item.name} — {self.quantity} {self.item.unit}"


class PurchaseCommitment(models.Model):
    """Expected inbound stock, used to make reorder suggestions inventory-aware."""

    class Status(models.TextChoices):
        PENDING = "pending", "Expected"
        RECEIVED = "received", "Received"
        CANCELLED = "cancelled", "Cancelled"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="purchase_commitments")
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="purchase_commitments")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    expected_delivery_date = models.DateField()
    reference = models.CharField(max_length=100, blank=True, default="")
    note = models.CharField(max_length=240, blank=True, default="")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_purchase_commitments")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="received_purchase_commitments")
    received_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["expected_delivery_date", "-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="purchase_commitment_quantity_positive"),
        ]
        indexes = [
            models.Index(fields=["organization", "status", "expected_delivery_date"], name="purchase_org_status_due_idx"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        errors = {}
        if self.organization_id and self.item_id and self.item.organization_id != self.organization_id:
            errors["item"] = "Choose an inventory item from this workspace."
        if self.item_id and self.item.status == InventoryItem.Status.DISCARDED:
            errors["item"] = "Archived inventory items cannot receive new purchase commitments."
        if self.item_id and self.item.expiry_date and self.item.expiry_date < timezone.localdate():
            errors["item"] = (
                "This inventory lot is already expired. Create a new inventory item for the new batch "
                "so its expiry date is tracked separately."
            )
        if self.expected_delivery_date and self.expected_delivery_date < timezone.localdate() and self.status == self.Status.PENDING:
            # Past dates are allowed only when explicitly recorded as received; they
            # must not silently count as future incoming stock.
            errors["expected_delivery_date"] = "For a past delivery, record the stock as received through the stock workflow."
        if (
            self.item_id and self.expected_delivery_date and self.item.expiry_date
            and self.expected_delivery_date > self.item.expiry_date
        ):
            errors["expected_delivery_date"] = (
                "The expected delivery date is after this inventory lot's expiry. "
                "Create a separate inventory item for the incoming batch and enter its own expiry date."
            )
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.item.name}: {self.quantity} {self.item.unit} due {self.expected_delivery_date}"


class DonationFeedback(models.Model):
    """One verified NGO review for a completed restaurant donation."""

    class ModerationStatus(models.TextChoices):
        PENDING = "pending", "Pending moderation"
        PUBLISHED = "published", "Published"
        HIDDEN = "hidden", "Hidden"

    listing = models.OneToOneField(SurplusListing, on_delete=models.CASCADE, related_name="feedback")
    donor_organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="donation_feedback_received")
    recipient_organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="donation_feedback_submitted")
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="donation_feedback")
    food_condition_rating = models.PositiveSmallIntegerField()
    taste_rating = models.PositiveSmallIntegerField()
    packaging_rating = models.PositiveSmallIntegerField()
    pickup_experience_rating = models.PositiveSmallIntegerField()
    overall_rating = models.PositiveSmallIntegerField()
    would_recommend = models.BooleanField(default=True)
    needs_follow_up = models.BooleanField(default=False, help_text="Private flag for platform administrators; not shown as a public review label.")
    comment = models.TextField(blank=True, default="", max_length=800)
    moderation_status = models.CharField(max_length=12, choices=ModerationStatus.choices, default=ModerationStatus.PENDING)
    moderation_note = models.CharField(max_length=240, blank=True, default="")
    moderated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="moderated_donation_feedback")
    moderated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(food_condition_rating__gte=1) & Q(food_condition_rating__lte=5), name="feedback_condition_rating_1_5"),
            models.CheckConstraint(condition=Q(taste_rating__gte=1) & Q(taste_rating__lte=5), name="feedback_taste_rating_1_5"),
            models.CheckConstraint(condition=Q(packaging_rating__gte=1) & Q(packaging_rating__lte=5), name="feedback_packaging_rating_1_5"),
            models.CheckConstraint(condition=Q(pickup_experience_rating__gte=1) & Q(pickup_experience_rating__lte=5), name="feedback_pickup_rating_1_5"),
            models.CheckConstraint(condition=Q(overall_rating__gte=1) & Q(overall_rating__lte=5), name="feedback_overall_rating_1_5"),
        ]
        indexes = [
            models.Index(fields=["donor_organization", "moderation_status", "-created_at"], name="feedback_donor_status_idx"),
            models.Index(fields=["recipient_organization", "-created_at"], name="feedback_recipient_idx"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        errors = {}
        if self.listing_id:
            listing = self.listing
            if listing.status != SurplusListing.Status.COMPLETED:
                errors["listing"] = "Feedback can only be submitted after a donation is completed."
            if listing.organization_id != self.donor_organization_id:
                errors["donor_organization"] = "The donor must match the completed listing."
            if listing.recipient_organization_id != self.recipient_organization_id:
                errors["recipient_organization"] = "The recipient must match the completed listing."
        if self.donor_organization_id and self.donor_organization.kind != Organization.Kind.RESTAURANT:
            errors["donor_organization"] = "Feedback must refer to a restaurant or food-business donor."
        if self.recipient_organization_id and self.recipient_organization.kind != Organization.Kind.NGO:
            errors["recipient_organization"] = "Only an NGO or community kitchen can submit donation feedback."
        if self.submitted_by_id and self.recipient_organization_id and self.submitted_by.organization_id != self.recipient_organization_id:
            errors["submitted_by"] = "The reviewer must belong to the recipient workspace."
        if errors:
            raise ValidationError(errors)

    @property
    def average_service_rating(self):
        return (self.food_condition_rating + self.taste_rating + self.packaging_rating + self.pickup_experience_rating) / 4

    def __str__(self):
        return f"Donation feedback #{self.pk} — {self.listing.item.name} ({self.overall_rating}/5)"


class HistoricalRecord(models.Model):
    """Historical sales, purchases and waste observations for non-AI data preparation.

    These records do not change current inventory quantity. Use the stock adjustment
    workflow for real-time stock movements; this model stores dated observations for
    future time-series modelling and analysis.
    """

    class RecordType(models.TextChoices):
        SALE = "sale", "Sales"
        PURCHASE = "purchase", "Purchases / receipts"
        WASTE = "waste", "Waste"

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual entry"
        CSV = "csv", "CSV import"
        POS = "pos", "POS export"
        OTHER = "other", "Other source"
        DEMO = "demo", "Synthetic demonstration data"

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="historical_records"
    )
    item = models.ForeignKey(
        InventoryItem, on_delete=models.PROTECT, related_name="historical_records"
    )
    record_type = models.CharField(max_length=10, choices=RecordType.choices)
    record_date = models.DateField(help_text="The date the sale, receipt, or waste event occurred.")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit = models.CharField(max_length=8, choices=InventoryItem.Unit.choices)
    reference = models.CharField(
        max_length=100, blank=True, default="",
        help_text="Optional unique line/event reference within this workspace and record type."
    )
    unit_price = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Optional sale price or purchase cost per unit. Not needed for quantity forecasts."
    )
    waste_reason = models.CharField(max_length=160, blank=True, default="")
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL)
    notes = models.CharField(max_length=240, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="created_historical_records"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-record_date", "-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="hist_record_quantity_positive"),
            models.CheckConstraint(
                condition=Q(unit_price__isnull=True) | Q(unit_price__gte=0),
                name="hist_record_unit_price_nonnegative",
            ),
            models.UniqueConstraint(
                fields=["organization", "record_type", "reference"],
                condition=~Q(reference=""),
                name="uniq_hist_org_type_ref",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "record_date"], name="hist_org_date_idx"),
            models.Index(fields=["organization", "item", "record_date"], name="hist_org_item_date_idx"),
            models.Index(fields=["organization", "record_type", "record_date"], name="hist_org_type_date_idx"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if self.organization_id and self.item_id and self.item.organization_id != self.organization_id:
            errors["item"] = "Select an inventory item from this workspace."
        if self.item_id and self.unit and self.item.unit != self.unit:
            errors["unit"] = f"Use the inventory item's unit ({self.item.unit}). Unit conversion is not performed."
        if self.record_date and self.record_date > timezone.localdate():
            errors["record_date"] = "Historical activity cannot be dated in the future."
        if errors:
            raise ValidationError(errors)

    @property
    def total_value(self):
        if self.unit_price is None:
            return None
        return self.quantity * self.unit_price

    def __str__(self):
        return f"{self.get_record_type_display()} — {self.item.name} — {self.record_date}"



class ForecastRun(models.Model):
    """Auditable, organization-scoped output of one item demand analysis."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="forecast_runs")
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="forecast_runs")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="forecast_runs")
    model_name = models.CharField(max_length=80)
    model_version = models.CharField(max_length=80, blank=True)
    horizon_days = models.PositiveSmallIntegerField(default=14)
    history_points = models.PositiveIntegerField(default=0)
    history_start = models.DateField()
    history_end = models.DateField()
    validation_metrics = models.JSONField(default=dict, blank=True)
    data_origin = models.CharField(max_length=24, default="workspace_history")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "-created_at"], name="forecast_org_created_idx")]
        constraints = [models.CheckConstraint(condition=Q(horizon_days__gte=1) & Q(horizon_days__lte=28), name="forecast_horizon_1_28")]

    def __str__(self):
        return f"{self.item.name} forecast ({self.created_at:%Y-%m-%d %H:%M})"


class DemandForecast(models.Model):
    run = models.ForeignKey(ForecastRun, on_delete=models.CASCADE, related_name="points")
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="demand_forecasts")
    forecast_date = models.DateField()
    predicted_quantity = models.DecimalField(max_digits=12, decimal_places=3)
    lower_quantity = models.DecimalField(max_digits=12, decimal_places=3)
    upper_quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit = models.CharField(max_length=8, choices=InventoryItem.Unit.choices)

    class Meta:
        ordering = ["forecast_date"]
        constraints = [
            models.UniqueConstraint(fields=["run", "forecast_date"], name="uniq_forecast_run_date"),
            models.CheckConstraint(condition=Q(predicted_quantity__gte=0), name="fc_pred_nonneg"),
            models.CheckConstraint(condition=Q(lower_quantity__gte=0), name="fc_lower_nonneg"),
            models.CheckConstraint(condition=Q(upper_quantity__gte=0), name="fc_upper_nonneg"),
            models.CheckConstraint(condition=Q(lower_quantity__lte=models.F("predicted_quantity")) & Q(predicted_quantity__lte=models.F("upper_quantity")), name="fc_bounds_consistent"),
        ]

    def __str__(self):
        return f"{self.item.name}: {self.forecast_date}"


class WasteRiskAssessment(models.Model):
    class Level(models.TextChoices):
        UNKNOWN = "unknown", "Unknown"
        LOW = "low", "Low"
        MODERATE = "moderate", "Moderate"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    run = models.OneToOneField(ForecastRun, on_delete=models.CASCADE, related_name="risk_assessment")
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="waste_risk_assessments")
    assessable = models.BooleanField(default=False)
    risk_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    risk_level = models.CharField(max_length=10, choices=Level.choices, default=Level.UNKNOWN)
    days_until_expiry = models.IntegerField(null=True, blank=True)
    forecast_sales_until_expiry = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    projected_surplus_quantity = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    forecast_window_limited = models.BooleanField(default=False)
    reason_codes = models.JSONField(default=list, blank=True)
    method_note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["item", "-created_at"], name="wasterisk_item_created_idx")]

    def __str__(self):
        return f"{self.item.name}: {self.risk_level}"


class ReorderRecommendation(models.Model):
    run = models.OneToOneField(ForecastRun, on_delete=models.CASCADE, related_name="reorder_recommendation")
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="reorder_recommendations")
    current_stock = models.DecimalField(max_digits=12, decimal_places=3)
    incoming_stock = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    forecast_demand = models.DecimalField(max_digits=12, decimal_places=3)
    safety_stock = models.DecimalField(max_digits=12, decimal_places=3)
    suggested_quantity = models.DecimalField(max_digits=12, decimal_places=3)
    demand_window_days = models.PositiveSmallIntegerField(default=7)
    storage_capacity = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    capacity_limited = models.BooleanField(default=False)
    warnings = models.JSONField(default=list, blank=True)
    method_note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["item", "-created_at"], name="reorder_item_created_idx")]
        constraints = [models.CheckConstraint(condition=Q(suggested_quantity__gte=0), name="reorder_suggest_nonneg")]

    def __str__(self):
        return f"{self.item.name}: order {self.suggested_quantity}"


class NGOFoodRequirement(models.Model):
    """An NGO's structured demand profile used by the surplus recommendation engine."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="food_requirements")
    category = models.ForeignKey(FoodCategory, on_delete=models.SET_NULL, null=True, blank=True, related_name="ngo_requirements")
    food_keywords = models.CharField(max_length=180, blank=True, default="", help_text="Comma-separated foods or dietary terms, e.g. rice, vegetables, milk.")
    min_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    max_quantity = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    unit = models.CharField(max_length=8, choices=InventoryItem.Unit.choices, default=InventoryItem.Unit.KG)
    radius_km = models.PositiveSmallIntegerField(default=25)
    priority = models.PositiveSmallIntegerField(default=3, help_text="1 = highest priority, 5 = normal priority.")
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=240, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["priority", "-updated_at"]
        constraints = [
            models.CheckConstraint(condition=Q(min_quantity__gte=0), name="ngo_need_min_qty_nonneg"),
            models.CheckConstraint(condition=Q(max_quantity__isnull=True) | Q(max_quantity__gte=models.F("min_quantity")), name="ngo_need_max_gte_min"),
            models.CheckConstraint(condition=Q(radius_km__gte=1) & Q(radius_km__lte=500), name="ngo_need_radius_1_500"),
            models.CheckConstraint(condition=Q(priority__gte=1) & Q(priority__lte=5), name="ngo_need_priority_1_5"),
        ]
        indexes = [models.Index(fields=["organization", "is_active", "priority"], name="ngo_need_org_active_idx")]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.organization_id and self.organization.kind != Organization.Kind.NGO:
            raise ValidationError({"organization": "Food requirements can only be created by NGO or community-kitchen workspaces."})
        if self.max_quantity is not None and self.max_quantity < self.min_quantity:
            raise ValidationError({"max_quantity": "Maximum quantity must be at least the minimum quantity."})

    def __str__(self):
        target = self.category.name if self.category_id else (self.food_keywords or "Any food")
        return f"{self.organization.name}: {target}"


class PickupAppointment(models.Model):
    """One shared pickup appointment for a requested/accepted surplus listing."""
    class Status(models.TextChoices):
        PROPOSED = "proposed", "Awaiting confirmation"
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    listing = models.OneToOneField(SurplusListing, on_delete=models.CASCADE, related_name="pickup_appointment")
    donor_organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="outgoing_pickup_appointments")
    recipient_organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="incoming_pickup_appointments")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PROPOSED)
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="proposed_pickup_appointments")
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="confirmed_pickup_appointments")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=240, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=models.F("starts_at")), name="pickup_end_after_start"),
        ]
        indexes = [models.Index(fields=["status", "starts_at"], name="pickup_status_start_idx")]

    def clean(self):
        from django.core.exceptions import ValidationError
        errors = {}
        if self.listing_id:
            listing = self.listing
            if listing.status not in {SurplusListing.Status.ACCEPTED, SurplusListing.Status.COMPLETED}:
                errors["listing"] = "Pickup scheduling is available after the restaurant accepts the NGO request."
            if listing.organization_id != self.donor_organization_id:
                errors["donor_organization"] = "Appointment donor must match the surplus listing."
            if listing.recipient_organization_id != self.recipient_organization_id:
                errors["recipient_organization"] = "Appointment recipient must match the surplus listing."
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            errors["ends_at"] = "Pickup end time must be after the start time."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Pickup #{self.listing_id} — {self.starts_at:%d %b %Y %H:%M}"


class PickupScheduleEvent(models.Model):
    """Immutable audit trail for proposed, changed and confirmed pickup slots."""
    appointment = models.ForeignKey(PickupAppointment, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="pickup_schedule_events")
    action = models.CharField(max_length=24)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    note = models.CharField(max_length=240, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class PlatformNotification(models.Model):
    """In-app notification addressed to an individual workspace user."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="platform_notifications")
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications")
    listing = models.ForeignKey(SurplusListing, on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications")
    appointment = models.ForeignKey(PickupAppointment, on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications")
    kind = models.CharField(max_length=32, default="update")
    title = models.CharField(max_length=120)
    message = models.CharField(max_length=400)
    action_url = models.CharField(max_length=300, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "read_at", "-created_at"], name="notify_user_read_created_idx")]

    def __str__(self):
        return f"{self.title} — {self.user.username}"
