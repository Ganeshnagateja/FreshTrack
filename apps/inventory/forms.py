from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from datetime import timedelta

from .models import DonationFeedback, FoodCategory, HistoricalRecord, InventoryItem, NGOFoodRequirement, PurchaseCommitment, SurplusListing


# Keep rating choices at module scope: the nested Meta class cannot resolve
# names defined only in the enclosing DonationFeedbackForm class namespace.
DONATION_RATING_CHOICES = (
    (1, "1 — Poor"),
    (2, "2 — Below expectations"),
    (3, "3 — Good"),
    (4, "4 — Very good"),
    (5, "5 — Excellent"),
)


class InventoryItemForm(forms.ModelForm):
    class Meta:
        model = InventoryItem
        fields = [
            "name", "category", "sku", "barcode", "quantity", "unit", "reorder_level",
            "safety_stock_quantity", "storage_capacity", "lead_time_days",
            "received_date", "expiry_date", "alert_days", "storage_location", "notes",
        ]
        widgets = {
            "received_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "expiry_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        self.organization = kwargs.pop("organization", None)
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["category"].queryset = FoodCategory.objects.all()
        self.fields["alert_days"].required = False
        self.fields["alert_days"].widget.attrs.update({"min": 0, "max": 365, "placeholder": "Use category default"})
        self.fields["sku"].required = False
        self.fields["barcode"].required = False
        self.fields["storage_location"].required = False
        self.fields["notes"].required = False
        self.fields["expiry_date"].required = False
        self.fields["received_date"].input_formats = ["%Y-%m-%d"]
        self.fields["expiry_date"].input_formats = ["%Y-%m-%d"]
        self.fields["quantity"].widget.attrs.update({"min": "0", "step": "0.001"})
        self.fields["reorder_level"].widget.attrs.update({"min": "0", "step": "0.001"})
        self.fields["safety_stock_quantity"].widget.attrs.update({"min": "0", "step": "0.001"})
        self.fields["storage_capacity"].required = False
        self.fields["storage_capacity"].widget.attrs.update({"min": "0", "step": "0.001", "placeholder": "No configured limit"})
        self.fields["lead_time_days"].widget.attrs.update({"min": "0", "max": "90", "step": "1"})

    def clean(self):
        cleaned = super().clean()
        received = cleaned.get("received_date")
        expiry = cleaned.get("expiry_date")
        if received and expiry and expiry < received:
            self.add_error("expiry_date", "Expiry date cannot be earlier than the received date.")
        if cleaned.get("alert_days") is not None and cleaned["alert_days"] > 365:
            self.add_error("alert_days", "Use an alert window from 0 to 365 days, or leave it blank for the category default.")
        if cleaned.get("quantity") is not None and cleaned["quantity"] < 0:
            self.add_error("quantity", "Quantity cannot be negative.")
        if cleaned.get("reorder_level") is not None and cleaned["reorder_level"] < 0:
            self.add_error("reorder_level", "Reorder level cannot be negative.")
        if cleaned.get("safety_stock_quantity") is not None and cleaned["safety_stock_quantity"] < 0:
            self.add_error("safety_stock_quantity", "Safety stock cannot be negative.")
        capacity = cleaned.get("storage_capacity")
        if capacity is not None and capacity < 0:
            self.add_error("storage_capacity", "Storage capacity cannot be negative.")
        if cleaned.get("lead_time_days") is not None and cleaned["lead_time_days"] > 90:
            self.add_error("lead_time_days", "Lead time must be 90 days or less.")
        if self.organization:
            for field_name, label in (("sku", "SKU"), ("barcode", "Barcode")):
                value = (cleaned.get(field_name) or "").strip()
                if not value:
                    continue
                duplicates = InventoryItem.objects.filter(organization=self.organization, **{field_name: value})
                if self.instance.pk:
                    duplicates = duplicates.exclude(pk=self.instance.pk)
                if duplicates.exists():
                    self.add_error(field_name, f"This {label.lower()} is already in use in this workspace.")
        return cleaned


class DemandAnalysisForm(forms.Form):
    BASE_MODEL_CHOICES = (("auto", "Auto-select using recent validation"),
                          ("lagged_gradient_boosting", "Lagged Gradient Boosting"),
                          ("seasonal_naive", "Weekly seasonal baseline"))
    HORIZON_CHOICES = ((7, "7 days"), (14, "14 days"), (28, "28 days"))
    item = forms.ModelChoiceField(queryset=InventoryItem.objects.none(), label="Product")
    horizon_days = forms.TypedChoiceField(choices=HORIZON_CHOICES, coerce=int, initial=14, label="Forecast horizon")
    model = forms.ChoiceField(choices=BASE_MODEL_CHOICES, initial="auto", label="Forecast method")
    assume_missing_zero = forms.BooleanField(required=False, label="My sales export is complete; missing dates mean zero sales")

    def __init__(self, *args, **kwargs):
        organization = kwargs.pop("organization", None)
        available_models = kwargs.pop("available_models", None) or {}
        super().__init__(*args, **kwargs)
        model_choices = list(self.BASE_MODEL_CHOICES)
        if available_models.get("prophet"):
            model_choices.append(("prophet", "Prophet (item-history fit)"))
        if available_models.get("lstm"):
            model_choices.append(("lstm", "LSTM (trained global model)"))
        self.fields["model"].choices = tuple(model_choices)
        self.fields["item"].queryset = InventoryItem.objects.filter(
            organization=organization, status=InventoryItem.Status.ACTIVE
        ).select_related("category").order_by("name")
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["assume_missing_zero"].widget.attrs["class"] = "form-check-input"


class StockAdjustmentForm(forms.Form):
    ACTIONS = (
        ("received", "Receive stock"),
        ("used", "Use / sell stock"),
        ("wasted", "Record as waste"),
    )
    action = forms.ChoiceField(choices=ACTIONS)
    quantity = forms.DecimalField(min_value=0.001, max_digits=12, decimal_places=3, label="Quantity")
    note = forms.CharField(max_length=240, required=False, widget=forms.TextInput(attrs={"placeholder": "Optional reason or reference"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class CSVImportForm(forms.Form):
    file = forms.FileField(help_text="CSV only · up to 5 MB")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["file"].widget.attrs.update({"class": "form-control", "accept": ".csv,text/csv"})

    def clean_file(self):
        file = self.cleaned_data["file"]
        if not file.name.lower().endswith(".csv"):
            raise ValidationError("Please upload a .csv file.")
        if file.size > 5 * 1024 * 1024:
            raise ValidationError("CSV files must be 5 MB or smaller.")
        return file


class APIKeyForm(forms.Form):
    name = forms.CharField(max_length=80, label="Integration name", widget=forms.TextInput(attrs={"placeholder": "e.g. Store POS"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].widget.attrs["class"] = "form-control"

class HistoricalRecordForm(forms.ModelForm):
    class Meta:
        model = HistoricalRecord
        fields = ["record_type", "item", "record_date", "quantity", "unit", "reference", "unit_price", "waste_reason", "notes"]
        widgets = {
            "record_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "quantity": forms.NumberInput(attrs={"min": "0.001", "step": "0.001"}),
            "unit_price": forms.NumberInput(attrs={"min": "0", "step": "0.01", "placeholder": "Optional"}),
            "reference": forms.TextInput(attrs={"placeholder": "Optional unique line/reference ID"}),
            "waste_reason": forms.TextInput(attrs={"placeholder": "e.g. spoilage, damaged packaging"}),
            "notes": forms.TextInput(attrs={"placeholder": "Optional context or source note"}),
        }

    def __init__(self, *args, **kwargs):
        self.organization = kwargs.pop("organization", None)
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["item"].queryset = InventoryItem.objects.filter(organization=self.organization).select_related("category").order_by("name")
        self.fields["record_date"].input_formats = ["%Y-%m-%d"]
        self.fields["reference"].required = False
        self.fields["unit_price"].required = False
        self.fields["waste_reason"].required = False
        self.fields["notes"].required = False
        self.fields["record_date"].initial = timezone.localdate()
        self.fields["unit"].help_text = "Must match the selected inventory item's unit. No unit conversion is performed."

    def clean(self):
        cleaned = super().clean()
        item = cleaned.get("item")
        reference = (cleaned.get("reference") or "").strip()
        cleaned["reference"] = reference
        record_type = cleaned.get("record_type")
        if item and self.organization and item.organization_id != self.organization.id:
            self.add_error("item", "Select an item from your workspace.")
        if reference and record_type and self.organization:
            duplicate = HistoricalRecord.objects.filter(
                organization=self.organization, record_type=record_type, reference=reference
            )
            if self.instance.pk:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                self.add_error("reference", "This reference already exists for this record type in your workspace.")
        price = cleaned.get("unit_price")
        if price is not None and price < 0:
            self.add_error("unit_price", "Unit price cannot be negative.")
        return cleaned


class HistoricalCSVImportForm(forms.Form):
    file = forms.FileField(help_text="Historical activity CSV only · up to 5 MB")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["file"].widget.attrs.update({"class": "form-control", "accept": ".csv,text/csv"})

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if not uploaded.name.lower().endswith(".csv"):
            raise ValidationError("Please upload a .csv file.")
        if uploaded.size > 5 * 1024 * 1024:
            raise ValidationError("CSV files must be 5 MB or smaller.")
        return uploaded


class HistoricalDatasetForm(forms.Form):
    GRAIN_CHOICES = (("daily", "Daily rows"), ("weekly", "Weekly totals (week starts Monday)"))
    start_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"))
    end_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"))
    grain = forms.ChoiceField(choices=GRAIN_CHOICES, widget=forms.Select(attrs={"class": "form-control"}))
    item = forms.ModelChoiceField(queryset=InventoryItem.objects.none(), required=False, label="Product (optional)", widget=forms.Select(attrs={"class": "form-control"}))
    fill_missing_dates = forms.BooleanField(
        required=False,
        label="Fill missing dates with zero activity",
        help_text="Only select this when your source data is complete for the selected product and period. Gaps are filled only between its first and last recorded dates.",
    )

    def __init__(self, *args, **kwargs):
        organization = kwargs.pop("organization", None)
        super().__init__(*args, **kwargs)
        self.fields["item"].queryset = InventoryItem.objects.filter(organization=organization).select_related("category").order_by("name")
        self.fields["start_date"].input_formats = ["%Y-%m-%d"]
        self.fields["end_date"].input_formats = ["%Y-%m-%d"]
        today = timezone.localdate()
        self.fields["start_date"].initial = today - timedelta(days=89)
        self.fields["end_date"].initial = today
        self.fields["grain"].initial = "daily"

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        today = timezone.localdate()
        if start and end and end < start:
            self.add_error("end_date", "End date must be on or after the start date.")
        if end and end > today:
            self.add_error("end_date", "Historical data cannot extend into the future.")
        if start and end and (end - start).days > 1825:
            self.add_error("end_date", "Choose a date range of five years or less.")
        return cleaned



class SurplusListingForm(forms.ModelForm):
    pickup_latitude = forms.DecimalField(required=False, max_digits=9, decimal_places=6, min_value=-90, max_value=90)
    pickup_longitude = forms.DecimalField(required=False, max_digits=9, decimal_places=6, min_value=-180, max_value=180)

    class Meta:
        model = SurplusListing
        fields = ["item", "quantity", "pickup_location", "pickup_latitude", "pickup_longitude", "available_from", "available_until", "note"]
        widgets = {
            "available_from": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "available_until": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "pickup_latitude": forms.NumberInput(attrs={"step": "0.000001", "placeholder": "Optional latitude"}),
            "pickup_longitude": forms.NumberInput(attrs={"step": "0.000001", "placeholder": "Optional longitude"}),
            "note": forms.Textarea(attrs={"rows": 2, "placeholder": "Packaging, pickup instructions or allergy details"}),
        }

    def __init__(self, *args, **kwargs):
        self.organization = kwargs.pop("organization", None)
        super().__init__(*args, **kwargs)
        self.fields["item"].queryset = InventoryItem.objects.filter(
            organization=self.organization,
            status=InventoryItem.Status.ACTIVE,
            quantity__gt=0,
        ).select_related("category").order_by("name")
        # New offers must publish an explicit pickup window. Existing records
        # created before this requirement may still have null window values.
        self.fields["available_from"].required = True
        self.fields["available_until"].required = True
        self.fields["pickup_latitude"].required = False
        self.fields["pickup_longitude"].required = False
        self.fields["note"].required = False
        self.fields["quantity"].min_value = 0.001
        self.fields["quantity"].widget.attrs.update({"min": "0.001", "step": "0.001"})
        self.fields["available_from"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["available_until"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["available_from"].initial = timezone.localtime().replace(second=0, microsecond=0)
        self.fields["available_from"].help_text = "Start of the collection window. Defaults to the current local time."
        self.fields["available_until"].help_text = "Required end of the collection window; it must be before or on the item's expiry date."
        self.fields["pickup_latitude"].help_text = "Optional exact pickup-point latitude. If omitted, the restaurant workspace coordinates are used."
        self.fields["pickup_longitude"].help_text = "Optional exact pickup-point longitude. Enter it together with latitude."
        self.fields["pickup_latitude"].widget.attrs.update({"step": "0.000001", "placeholder": "Optional latitude"})
        self.fields["pickup_longitude"].widget.attrs.update({"step": "0.000001", "placeholder": "Optional longitude"})
        self.fields["pickup_location"].widget.attrs.update({"placeholder": "Address or collection point"})
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        item = cleaned.get("item")
        quantity = cleaned.get("quantity")
        if item and quantity and quantity > item.quantity:
            self.add_error("quantity", f"Only {item.quantity} {item.unit} is currently recorded for this item.")
        if item and item.expiry_date and item.expiry_date < timezone.localdate():
            self.add_error("item", "Expired inventory cannot be listed for donation.")
        available_from = cleaned.get("available_from")
        available_until = cleaned.get("available_until")
        if available_until and available_until <= timezone.now():
            self.add_error("available_until", "Pickup availability must end in the future.")
        if available_from and available_until and available_until <= available_from:
            self.add_error("available_until", "Availability end must be after the start time.")
        if item and item.expiry_date:
            if available_from and timezone.localtime(available_from).date() > item.expiry_date:
                self.add_error("available_from", "Pickup availability cannot start after the item's expiry date.")
            if available_until and timezone.localtime(available_until).date() > item.expiry_date:
                self.add_error("available_until", "Pickup availability cannot extend beyond the item's expiry date.")
        latitude, longitude = cleaned.get("pickup_latitude"), cleaned.get("pickup_longitude")
        if (latitude is None) != (longitude is None):
            self.add_error("pickup_latitude", "Enter both pickup coordinates, or leave both blank.")
            self.add_error("pickup_longitude", "Enter both pickup coordinates, or leave both blank.")
        return cleaned


class PurchaseCommitmentForm(forms.ModelForm):
    class Meta:
        model = PurchaseCommitment
        fields = ["item", "quantity", "expected_delivery_date", "reference", "note"]
        widgets = {
            "expected_delivery_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "reference": forms.TextInput(attrs={"placeholder": "Supplier PO / invoice reference (optional)"}),
            "note": forms.TextInput(attrs={"placeholder": "Supplier, delivery details or note (optional)"}),
        }

    def __init__(self, *args, **kwargs):
        self.organization = kwargs.pop("organization", None)
        super().__init__(*args, **kwargs)
        self.fields["item"].queryset = InventoryItem.objects.filter(
            organization=self.organization,
        ).exclude(status=InventoryItem.Status.DISCARDED).select_related("category").order_by("name")
        self.fields["expected_delivery_date"].input_formats = ["%Y-%m-%d"]
        self.fields["item"].help_text = (
            "Use a separate inventory record for each expiry lot. If this delivery has a different expiry date, "
            "create a new item record with its own expiry date before adding the commitment."
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["quantity"].widget.attrs.update({"min": "0.001", "step": "0.001"})
        self.fields["reference"].required = False
        self.fields["note"].required = False

    def clean(self):
        cleaned = super().clean()
        item = cleaned.get("item")
        if item and self.organization and item.organization_id != self.organization.pk:
            self.add_error("item", "Choose an item from this workspace.")
        if item and item.expiry_date and item.expiry_date < timezone.localdate():
            self.add_error(
                "item",
                "This inventory lot is already expired. Create a new item for the incoming batch so its expiry date is tracked separately.",
            )
        if cleaned.get("expected_delivery_date") and cleaned["expected_delivery_date"] < timezone.localdate():
            self.add_error("expected_delivery_date", "Expected delivery must be today or a future date. Use stock adjustment for deliveries that have already arrived.")
        return cleaned


class DonationFeedbackForm(forms.ModelForm):
    # Public class alias is useful for any callers that need the same choices.
    RATING_CHOICES = DONATION_RATING_CHOICES

    class Meta:
        model = DonationFeedback
        fields = [
            "food_condition_rating", "taste_rating", "packaging_rating", "pickup_experience_rating",
            "overall_rating", "would_recommend", "needs_follow_up", "comment",
        ]
        widgets = {
            "food_condition_rating": forms.Select(choices=DONATION_RATING_CHOICES),
            "taste_rating": forms.Select(choices=DONATION_RATING_CHOICES),
            "packaging_rating": forms.Select(choices=DONATION_RATING_CHOICES),
            "pickup_experience_rating": forms.Select(choices=DONATION_RATING_CHOICES),
            "overall_rating": forms.Select(choices=DONATION_RATING_CHOICES),
            "comment": forms.Textarea(attrs={"rows": 4, "placeholder": "Share practical feedback about food condition, packaging or pickup coordination (optional)."}),
        }
        labels = {
            "food_condition_rating": "Food quality and condition at handoff",
            "taste_rating": "Taste and flavour (when applicable)",
            "packaging_rating": "Packaging and handling",
            "pickup_experience_rating": "Pickup coordination",
            "overall_rating": "Overall donation experience",
            "would_recommend": "Would you work with this donor again?",
            "needs_follow_up": "Flag this feedback for private administrator follow-up",
            "comment": "Additional feedback",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["needs_follow_up"].widget.attrs["class"] = "form-check-input"
        self.fields["would_recommend"].widget.attrs["class"] = "form-check-input"
        self.fields["comment"].required = False


class NGOFoodRequirementForm(forms.ModelForm):
    class Meta:
        model = NGOFoodRequirement
        fields = ["category", "food_keywords", "min_quantity", "max_quantity", "unit", "radius_km", "priority", "notes", "is_active"]
        widgets = {
            "food_keywords": forms.TextInput(attrs={"placeholder": "e.g. rice, vegetables, milk"}),
            "notes": forms.TextInput(attrs={"placeholder": "Dietary, packaging or delivery preferences (optional)"}),
        }
        labels = {"radius_km": "Preferred search radius (km)", "priority": "Priority (1 is highest)"}

    def __init__(self, *args, **kwargs):
        self.organization = kwargs.pop("organization", None)
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = FoodCategory.objects.all()
        self.fields["category"].required = False
        self.fields["food_keywords"].required = False
        self.fields["max_quantity"].required = False
        self.fields["notes"].required = False
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["min_quantity"].widget.attrs.update({"min": "0", "step": "0.001"})
        self.fields["max_quantity"].widget.attrs.update({"min": "0", "step": "0.001"})
        self.fields["radius_km"].widget.attrs.update({"min": "1", "max": "500"})
        self.fields["priority"].widget.attrs.update({"min": "1", "max": "5"})

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("category") and not (cleaned.get("food_keywords") or "").strip():
            self.add_error("food_keywords", "Select a food category or enter at least one food keyword.")
        if cleaned.get("min_quantity") is not None and cleaned["min_quantity"] < 0:
            self.add_error("min_quantity", "Minimum quantity cannot be negative.")
        if cleaned.get("max_quantity") is not None and cleaned["max_quantity"] < 0:
            self.add_error("max_quantity", "Maximum quantity cannot be negative.")
        if cleaned.get("max_quantity") is not None and cleaned.get("min_quantity") is not None and cleaned["max_quantity"] < cleaned["min_quantity"]:
            self.add_error("max_quantity", "Maximum quantity must be at least the minimum quantity.")
        if cleaned.get("radius_km") is not None and not 1 <= cleaned["radius_km"] <= 500:
            self.add_error("radius_km", "Search radius must be between 1 and 500 km.")
        if cleaned.get("priority") is not None and not 1 <= cleaned["priority"] <= 5:
            self.add_error("priority", "Priority must be between 1 (highest) and 5.")
        return cleaned


class PickupAppointmentForm(forms.Form):
    starts_at = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        label="Pickup starts",
    )
    ends_at = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        label="Pickup ends",
    )
    note = forms.CharField(max_length=240, required=False, widget=forms.TextInput(attrs={"placeholder": "Gate, contact person, vehicle or handling details (optional)"}))

    def __init__(self, *args, **kwargs):
        self.existing_appointment = kwargs.pop("existing_appointment", None)
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        if self.existing_appointment and not self.is_bound:
            self.initial.setdefault("starts_at", timezone.localtime(self.existing_appointment.starts_at))
            self.initial.setdefault("ends_at", timezone.localtime(self.existing_appointment.ends_at))
            self.initial.setdefault("note", self.existing_appointment.note)

    def clean(self):
        cleaned = super().clean()
        starts = cleaned.get("starts_at")
        ends = cleaned.get("ends_at")
        if starts and ends:
            if ends <= starts:
                self.add_error("ends_at", "Pickup end time must be after the start time.")
            if starts <= timezone.now():
                self.add_error("starts_at", "Choose a future pickup slot.")
            if timezone.localtime(starts).date() > timezone.localdate() + timedelta(days=60):
                self.add_error("starts_at", "Pickup slots can be scheduled up to 60 days ahead.")
            if timezone.localtime(ends).date() > timezone.localdate() + timedelta(days=60):
                self.add_error("ends_at", "Pickup slots must end within the 60-day scheduling window.")
        return cleaned
