from decimal import Decimal
from uuid import uuid4

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.utils.text import slugify

from .models import Organization, User


class RegisterForm(UserCreationForm):
    organization_name = forms.CharField(max_length=140, label="Business or organization name")
    first_name = forms.CharField(max_length=150, label="Your name")
    email = forms.EmailField()
    address = forms.CharField(max_length=220, required=False, widget=forms.TextInput(attrs={"placeholder": "Street address / collection location"}))
    city = forms.CharField(max_length=100, required=False)
    state = forms.CharField(max_length=100, required=False)
    postal_code = forms.CharField(max_length=16, required=False)
    contact_phone = forms.CharField(max_length=24, required=False)
    latitude = forms.DecimalField(max_digits=9, decimal_places=6, required=False, min_value=-90, max_value=90, help_text="Optional; improves distance-based matching.")
    longitude = forms.DecimalField(max_digits=9, decimal_places=6, required=False, min_value=-180, max_value=180)

    class Meta:
        model = User
        fields = ("username", "first_name", "email")

    def __init__(self, *args, organization_kind=Organization.Kind.RESTAURANT, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization_kind = organization_kind
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["username"].help_text = "Used when you sign in."
        self.fields["password1"].help_text = "Use at least 8 characters and avoid common passwords."
        for name in ("address", "city", "state", "postal_code", "contact_phone", "latitude", "longitude"):
            self.fields[name].widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        latitude, longitude = cleaned.get("latitude"), cleaned.get("longitude")
        if bool(latitude is not None) != bool(longitude is not None):
            self.add_error("latitude", "Enter both latitude and longitude, or leave both blank.")
            self.add_error("longitude", "Enter both latitude and longitude, or leave both blank.")
        if latitude is not None and not Decimal("-90") <= latitude <= Decimal("90"):
            self.add_error("latitude", "Latitude must be between -90 and 90.")
        if longitude is not None and not Decimal("-180") <= longitude <= Decimal("180"):
            self.add_error("longitude", "Longitude must be between -180 and 180.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        org_name = self.cleaned_data["organization_name"].strip()
        user.first_name = self.cleaned_data["first_name"].strip()
        user.email = self.cleaned_data["email"].strip().lower()
        if not commit:
            user._pending_organization_name = org_name
            user._pending_organization_kind = self.organization_kind
            return user

        base_slug = slugify(org_name)[:130] or "workspace"
        slug = f"{base_slug}-{uuid4().hex[:6]}"
        with transaction.atomic():
            organization = Organization.objects.create(
                name=org_name,
                slug=slug,
                kind=self.organization_kind,
                address=self.cleaned_data.get("address", "").strip(),
                city=self.cleaned_data.get("city", "").strip(),
                state=self.cleaned_data.get("state", "").strip(),
                postal_code=self.cleaned_data.get("postal_code", "").strip(),
                contact_phone=self.cleaned_data.get("contact_phone", "").strip(),
                latitude=self.cleaned_data.get("latitude"),
                longitude=self.cleaned_data.get("longitude"),
            )
            user.organization = organization
            user.save()
        return user


class OrganizationProfileForm(forms.ModelForm):
    class Meta:
        model = Organization
        fields = ["address", "city", "state", "postal_code", "contact_phone", "latitude", "longitude"]
        widgets = {"address": forms.TextInput(attrs={"placeholder": "Street address / main collection point"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.required = False
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["latitude"].min_value = -90
        self.fields["latitude"].max_value = 90
        self.fields["longitude"].min_value = -180
        self.fields["longitude"].max_value = 180

    def clean(self):
        cleaned = super().clean()
        latitude, longitude = cleaned.get("latitude"), cleaned.get("longitude")
        if bool(latitude is not None) != bool(longitude is not None):
            self.add_error("latitude", "Enter both latitude and longitude, or leave both blank.")
            self.add_error("longitude", "Enter both latitude and longitude, or leave both blank.")
        if latitude is not None and not Decimal("-90") <= latitude <= Decimal("90"):
            self.add_error("latitude", "Latitude must be between -90 and 90.")
        if longitude is not None and not Decimal("-180") <= longitude <= Decimal("180"):
            self.add_error("longitude", "Longitude must be between -180 and 180.")
        return cleaned
