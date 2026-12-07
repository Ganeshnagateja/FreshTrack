from decimal import Decimal

from django.db import transaction
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework import status

from .authentication import OrganizationAPIKeyAuthentication
from .models import FoodCategory, InventoryItem, InventoryTransaction
from .serializers import FoodCategorySerializer, InventoryItemSerializer
from .services import create_transaction


class TenantScopedMixin:
    authentication_classes = [OrganizationAPIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def tenant_id(self):
        auth = getattr(self.request, "auth", None)
        if auth is not None and hasattr(auth, "organization_id"):
            return auth.organization_id
        return getattr(self.request.user, "organization_id", None)


class InventoryItemViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = InventoryItemSerializer

    def get_queryset(self):
        organization_id = self.tenant_id()
        if not organization_id:
            return InventoryItem.objects.none()
        return InventoryItem.objects.filter(organization_id=organization_id).exclude(
            status=InventoryItem.Status.DISCARDED
        ).select_related("category")

    @transaction.atomic
    def perform_create(self, serializer):
        organization_id = self.tenant_id()
        if not organization_id:
            raise ValidationError("The authenticated account is not linked to a workspace.")
        quantity = serializer.validated_data.get("quantity", Decimal("0"))
        status_value = InventoryItem.Status.ACTIVE if quantity > 0 else InventoryItem.Status.DEPLETED
        item = serializer.save(
            organization_id=organization_id,
            created_by=self.request.user,
            status=status_value,
        )
        create_transaction(
            item=item, organization_id=organization_id, actor=self.request.user,
            kind=InventoryTransaction.Kind.CREATED, delta=quantity, after=quantity,
            note="Created through REST API",
        )

    @transaction.atomic
    def perform_update(self, serializer):
        item_before = self.get_object()
        before = item_before.quantity
        item = serializer.save()
        delta = item.quantity - before
        if delta:
            create_transaction(
                item=item, organization_id=self.tenant_id(), actor=self.request.user,
                kind=InventoryTransaction.Kind.ADJUSTED, delta=delta, after=item.quantity,
                note="Updated through REST API",
            )
        if item.quantity <= 0:
            item.status = InventoryItem.Status.DEPLETED
            item.save(update_fields=["status"])
        elif item.status == InventoryItem.Status.DEPLETED:
            item.status = InventoryItem.Status.ACTIVE
            item.save(update_fields=["status"])

    @transaction.atomic
    def perform_destroy(self, instance):
        quantity = instance.quantity
        instance.status = InventoryItem.Status.DISCARDED
        instance.quantity = Decimal("0")
        instance.save(update_fields=["status", "quantity", "updated_at"])
        create_transaction(
            item=instance, organization_id=self.tenant_id(), actor=self.request.user,
            kind=InventoryTransaction.Kind.DISCARDED, delta=-quantity, after=Decimal("0"),
            note="Archived through REST API",
        )


class FoodCategoryViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = FoodCategorySerializer
    queryset = FoodCategory.objects.all()
