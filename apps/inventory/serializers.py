from rest_framework import serializers
from .models import FoodCategory, InventoryItem


class FoodCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = FoodCategory
        fields = ["id", "name", "slug", "perishability", "storage_guidance", "default_alert_days", "default_storage_temperature"]
        read_only_fields = fields


class InventoryItemSerializer(serializers.ModelSerializer):
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=0)
    reorder_level = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=0)
    safety_stock_quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=0, required=False)
    storage_capacity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=0, required=False, allow_null=True)
    lead_time_days = serializers.IntegerField(min_value=0, max_value=90, required=False)
    alert_days = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=365)
    category_name = serializers.CharField(source="category.name", read_only=True)
    days_until_expiry = serializers.IntegerField(read_only=True, allow_null=True)
    expiry_state = serializers.CharField(read_only=True)

    class Meta:
        model = InventoryItem
        fields = [
            "id", "name", "sku", "barcode", "category", "category_name", "quantity", "unit",
            "reorder_level", "safety_stock_quantity", "storage_capacity", "lead_time_days",
            "received_date", "expiry_date", "alert_days", "storage_location",
            "notes", "status", "days_until_expiry", "expiry_state", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "status", "created_at", "updated_at"]

    def _validate_workspace_identifier(self, field_name, value):
        value = (value or "").strip()
        if not value:
            return value
        request = self.context.get("request")
        if request is None:
            return value
        organization_id = getattr(getattr(request, "auth", None), "organization_id", None) or getattr(request.user, "organization_id", None)
        if not organization_id:
            return value
        matches = InventoryItem.objects.filter(organization_id=organization_id, **{field_name: value})
        if self.instance:
            matches = matches.exclude(pk=self.instance.pk)
        if matches.exists():
            raise serializers.ValidationError(f"This {field_name} is already in use in this workspace.")
        return value

    def validate_sku(self, value):
        return self._validate_workspace_identifier("sku", value)

    def validate_barcode(self, value):
        return self._validate_workspace_identifier("barcode", value)

    def validate(self, attrs):
        received = attrs.get("received_date", getattr(self.instance, "received_date", None))
        expiry = attrs.get("expiry_date", getattr(self.instance, "expiry_date", None))
        if received and expiry and expiry < received:
            raise serializers.ValidationError({"expiry_date": "Expiry date cannot be earlier than received date."})
        return attrs
