"""Session-authenticated JSON API for the FreshTrack Flutter/PWA client.

All tenant filters are enforced server-side. This module deliberately keeps the
existing Django session and PostgreSQL data model as the source of truth.
"""
import json
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_protect
from django.views.decorators.http import require_http_methods

from apps.accounts.models import Organization
from .models import (
    DonationFeedback, FoodCategory, HistoricalRecord, InventoryItem,
    InventoryTransaction, SurplusDonationLog, NGOFoodRequirement, PickupAppointment,
    PickupScheduleEvent, PlatformNotification, PurchaseCommitment,
    SurplusListing, WasteRiskAssessment, ReorderRecommendation, ForecastRun, DemandForecast,
)
from .services import create_transaction
from .ai_services import MLServiceError, get_ml_health, run_item_analysis
from .notifications import notify_organization


def _body(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return None


def _json(data, status=200):
    return JsonResponse(data, status=status, safe=not isinstance(data, list))


def _error(message, status=400):
    return _json({"error": str(message)}, status)


def _user(request):
    return request.user if request.user.is_authenticated and request.user.is_active else None


def _org(request, kinds=None):
    user = _user(request)
    if not user or not user.organization_id:
        return None
    org = user.organization
    if kinds and org.kind not in kinds:
        return None
    return org


def _serialize_item(item):
    return {
        "id": item.pk, "name": item.name, "sku": item.sku, "barcode": item.barcode,
        "category": item.category_id, "category_name": item.category.name,
        "quantity": float(item.quantity), "unit": item.unit,
        "reorder_level": float(item.reorder_level),
        "safety_stock_quantity": float(item.safety_stock_quantity),
        "storage_capacity": float(item.storage_capacity) if item.storage_capacity is not None else None,
        "lead_time_days": item.lead_time_days, "received_date": item.received_date.isoformat() if item.received_date else None,
        "expiry_date": item.expiry_date.isoformat() if item.expiry_date else None,
        "alert_days": item.alert_days, "storage_location": item.storage_location,
        "notes": item.notes, "status": item.status, "expiry_state": item.expiry_state,
        "days_until_expiry": item.days_until_expiry,
    }


def _serialize_listing(x):
    return {
        "id": x.pk, "item_id": x.item_id, "food": x.item.name, "category": x.item.category.name,
        "quantity": float(x.quantity), "unit": x.item.unit, "donor_id": x.organization_id,
        "donor": x.organization.name, "recipient_id": x.recipient_organization_id,
        "recipient": x.recipient_organization.name if x.recipient_organization_id else None,
        "pickup_location": x.pickup_location, "pickup_latitude": float(x.pickup_latitude) if x.pickup_latitude is not None else None,
        "pickup_longitude": float(x.pickup_longitude) if x.pickup_longitude is not None else None,
        "available_from": x.available_from.isoformat() if x.available_from else None,
        "available_until": x.available_until.isoformat() if x.available_until else None,
        "expiry_date": x.item.expiry_date.isoformat() if x.item.expiry_date else None,
        "status": x.status, "note": x.note,
    }


def _serialize_pickup(x):
    return {
        "id": x.pk, "listing_id": x.listing_id, "food": x.listing.item.name,
        "quantity": float(x.listing.quantity), "unit": x.listing.item.unit,
        "donor": x.donor_organization.name, "recipient": x.recipient_organization.name,
        "starts_at": x.starts_at.isoformat(), "ends_at": x.ends_at.isoformat(),
        "status": x.status, "note": x.note,
        "donor_id": x.donor_organization_id, "recipient_id": x.recipient_organization_id,
        "proposed_by_organization_id": x.proposed_by.organization_id if x.proposed_by_id else None,
        "events": [{"action": e.action, "starts_at": e.starts_at.isoformat(), "ends_at": e.ends_at.isoformat(),
                    "note": e.note, "created_at": e.created_at.isoformat()}
                   for e in x.events.order_by("created_at")],
    }


@ensure_csrf_cookie
@require_http_methods(["GET"])
def csrf(request):
    return _json({"csrf_token": get_token(request)})


@csrf_protect
@require_http_methods(["POST"])
def auth_login(request):
    data = _body(request)
    if data is None:
        return _error("Invalid JSON body.")
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    user = authenticate(request, username=username, password=password)
    if not user or not user.is_active or (user.is_staff and not user.is_superuser):
        return _error("Invalid username or password. Staff accounts must use the administrator sign-in.", 400)
    login(request, user)
    return _json({"authenticated": True, "user": _user_payload(user)})


def _user_payload(user):
    org = user.organization
    return {
        "id": user.pk, "username": user.username, "display_name": user.display_name,
        "email": user.email, "role": user.portal_role,
        "organization": ({"id": org.pk, "name": org.name, "kind": org.kind,
                          "address": org.address, "city": org.city, "state": org.state,
                          "postal_code": org.postal_code, "contact_phone": org.contact_phone,
                          "latitude": float(org.latitude) if org.latitude is not None else None,
                          "longitude": float(org.longitude) if org.longitude is not None else None} if org else None),
    }


@csrf_protect
@require_http_methods(["POST"])
def auth_register(request, kind):
    if _user(request):
        return _error("Sign out before creating another workspace.", 400)
    if kind not in (Organization.Kind.RESTAURANT, Organization.Kind.NGO):
        return _error("Choose a restaurant or NGO workspace.", 400)
    data = _body(request)
    if data is None:
        return _error("Invalid JSON body.")
    from apps.accounts.forms import RegisterForm
    form = RegisterForm(data, organization_kind=kind)
    if not form.is_valid():
        errors = {field: [str(message) for message in messages] for field, messages in form.errors.items()}
        return _json({"error": "Please correct the registration details.", "fields": errors}, 400)
    user = form.save()
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return _json({"authenticated": True, "user": _user_payload(user)}, 201)


@require_http_methods(["GET"])
def auth_session(request):
    user = _user(request)
    if not user:
        return _error("Authentication required.", 401)
    return _json({"authenticated": True, "user": _user_payload(user), "role": user.portal_role})


@csrf_protect
@require_http_methods(["POST"])
def auth_logout(request):
    if not _user(request):
        return _error("Authentication required.", 401)
    logout(request)
    return _json({"authenticated": False})


@csrf_protect
@require_http_methods(["POST"])
def workspace_setup(request):
    user = _user(request)
    if not user:
        return _error("Authentication required.", 401)
    if user.organization_id:
        return _error("This account already has a workspace.", 400)
    data = _body(request)
    if data is None:
        return _error("Invalid JSON body.")
    name = str(data.get("organization_name", "")).strip()
    kind = data.get("organization_kind", Organization.Kind.RESTAURANT)
    if kind not in {Organization.Kind.RESTAURANT, Organization.Kind.NGO}:
        return _error("Choose a restaurant or NGO workspace.")
    if not name:
        return _error("Enter a business or organization name.")
    from uuid import uuid4
    from django.utils.text import slugify
    slug = f"{slugify(name)[:130] or 'workspace'}-{uuid4().hex[:6]}"
    org = Organization.objects.create(name=name, slug=slug, kind=kind)
    user.organization = org
    user.save(update_fields=["organization"])
    return _json({"authenticated": True, "user": _user_payload(user)}, 201)


@require_http_methods(["GET", "POST", "PATCH"])
def workspace(request):
    org = _org(request)
    if not org:
        return _error("Workspace access required.", 403)
    if request.method == "GET":
        return _json(_user_payload(request.user)["organization"])
    data = _body(request)
    if data is None:
        return _error("Invalid JSON body.")
    allowed = ["name", "address", "city", "state", "postal_code", "contact_phone", "latitude", "longitude"]
    for field in allowed:
        if field in data:
            value = data[field]
            if field in ("latitude", "longitude"):
                value = None if value in (None, "") else value
            else:
                value = value or ""
            setattr(org, field, value)
    try:
        if bool(org.latitude is not None) != bool(org.longitude is not None):
            raise ValueError("Enter both latitude and longitude, or leave both blank.")
        org.full_clean()
        org.save()
    except Exception as exc:
        return _error(exc)
    return _json(_user_payload(request.user)["organization"])


@require_http_methods(["GET", "POST"])
def inventory(request):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org:
        return _error("Restaurant workspace required.", 403)
    if request.method == "GET":
        qs = InventoryItem.objects.filter(organization=org).exclude(status=InventoryItem.Status.DISCARDED).select_related("category")
        q = request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(sku__icontains=q) | Q(barcode__icontains=q))
        return _json([_serialize_item(x) for x in qs.order_by("expiry_date", "name")])
    data = _body(request)
    if data is None:
        return _error("Invalid JSON body.")
    try:
        category = FoodCategory.objects.get(pk=data.get("category"))
        qty = Decimal(str(data.get("quantity", 0)))
        if qty < 0: raise ValueError("Quantity cannot be negative.")
        item = InventoryItem(
            organization=org, created_by=request.user, category=category,
            name=str(data.get("name", "")).strip(), quantity=qty,
            unit=data.get("unit", "kg"), sku=data.get("sku", ""), barcode=data.get("barcode", ""),
            reorder_level=Decimal(str(data.get("reorder_level", 0))),
            safety_stock_quantity=Decimal(str(data.get("safety_stock_quantity", 0))),
            storage_capacity=Decimal(str(data["storage_capacity"])) if data.get("storage_capacity") not in (None, "") else None,
            lead_time_days=int(data.get("lead_time_days", 2)),
            received_date=parse_date(data["received_date"]) if data.get("received_date") else timezone.localdate(),
            expiry_date=parse_date(data["expiry_date"]) if data.get("expiry_date") else None,
            alert_days=int(data["alert_days"]) if data.get("alert_days") not in (None, "") else None,
            storage_location=data.get("storage_location", ""), notes=data.get("notes", ""),
            status=InventoryItem.Status.ACTIVE if qty > 0 else InventoryItem.Status.DEPLETED,
        )
        item.full_clean(); item.save()
        create_transaction(item=item, organization=org, actor=request.user, kind=InventoryTransaction.Kind.CREATED, delta=qty, after=qty, note="Created through Flutter")
        return _json(_serialize_item(item), 201)
    except FoodCategory.DoesNotExist:
        return _error("The selected food category does not exist. Refresh categories and choose one from the list.")
    except Exception as exc:
        return _error(exc)


@transaction.atomic
@require_http_methods(["GET", "PATCH", "DELETE"])
def inventory_detail(request, pk):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    try: item = InventoryItem.objects.select_related("category").get(pk=pk, organization=org)
    except InventoryItem.DoesNotExist: return _error("Inventory item not found.", 404)
    if request.method == "GET": return _json(_serialize_item(item))
    if request.method == "DELETE":
        before = item.quantity
        item.quantity = 0; item.status = InventoryItem.Status.DISCARDED
        item.save(update_fields=["quantity", "status", "updated_at"])
        create_transaction(item=item, organization=org, actor=request.user, kind=InventoryTransaction.Kind.DISCARDED, delta=-before, after=0, note="Archived through Flutter")
        return _json({"ok": True})
    data = _body(request)
    if data is None: return _error("Invalid JSON body.")
    before = item.quantity
    try:
        for field in ["name", "sku", "barcode", "unit", "reorder_level", "safety_stock_quantity", "storage_capacity", "lead_time_days", "received_date", "expiry_date", "alert_days", "storage_location", "notes"]:
            if field in data:
                value = data[field]
                if field in ("received_date", "expiry_date"): value = parse_date(value) if value else None
                if field in ("reorder_level", "safety_stock_quantity", "storage_capacity"): value = Decimal(str(value)) if value not in (None, "") else None
                setattr(item, field, value)
        if "category" in data: item.category = FoodCategory.objects.get(pk=data["category"])
        if "quantity" in data: item.quantity = Decimal(str(data["quantity"]))
        item.status = InventoryItem.Status.ACTIVE if item.quantity > 0 else InventoryItem.Status.DEPLETED
        item.full_clean(); item.save()
        delta = item.quantity - before
        if delta: create_transaction(item=item, organization=org, actor=request.user, kind=InventoryTransaction.Kind.ADJUSTED, delta=delta, after=item.quantity, note="Edited through Flutter")
        return _json(_serialize_item(item))
    except Exception as exc: return _error(exc)


@transaction.atomic
@require_http_methods(["POST"])
def stock_adjust(request, pk):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    data = _body(request)
    try:
        item = InventoryItem.objects.select_for_update().get(pk=pk, organization=org)
        action = data.get("action"); qty = Decimal(str(data.get("quantity")))
        if qty <= 0: raise ValueError("Quantity must be greater than zero.")
        before = item.quantity
        if action == "received":
            item.quantity += qty; kind = InventoryTransaction.Kind.RECEIVED; delta = qty
        elif action == "used":
            if qty > before: raise ValueError("Cannot use more stock than is available.")
            item.quantity -= qty; kind = InventoryTransaction.Kind.USED; delta = -qty
        elif action == "wasted":
            if qty > before: raise ValueError("Cannot waste more stock than is available.")
            item.quantity -= qty; kind = InventoryTransaction.Kind.WASTED; delta = -qty
        else: raise ValueError("Choose received, used or wasted.")
        item.status = InventoryItem.Status.ACTIVE if item.quantity > 0 else InventoryItem.Status.DEPLETED
        item.save(update_fields=["quantity", "status", "updated_at"])
        create_transaction(item=item, organization=org, actor=request.user, kind=kind, delta=delta, after=item.quantity, note=data.get("note", ""))
        return _json(_serialize_item(item))
    except InventoryItem.DoesNotExist: return _error("Inventory item not found.", 404)
    except Exception as exc: return _error(exc)


@require_http_methods(["GET"])
def categories(request):
    if not _user(request): return _error("Authentication required.", 401)
    return _json([{"id": c.pk, "name": c.name, "slug": c.slug, "perishability": c.perishability,
                   "storage_guidance": c.storage_guidance, "default_alert_days": c.default_alert_days}
                  for c in FoodCategory.objects.all()])


@require_http_methods(["GET"])
def transactions(request):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    qs = InventoryTransaction.objects.filter(organization=org).select_related("item", "actor")[:200]
    return _json([{"id": x.pk, "item": x.item.name, "kind": x.kind, "quantity_delta": float(x.quantity_delta),
                   "quantity_after": float(x.quantity_after), "unit": x.item.unit, "note": x.note,
                   "actor": x.actor.username if x.actor else None, "created_at": x.created_at.isoformat()} for x in qs])


@require_http_methods(["GET"])
def marketplace(request):
    org = _org(request)
    if not org: return _error("Workspace access required.", 403)
    qs = SurplusListing.objects.select_related("item__category", "organization", "recipient_organization")
    if org.kind == Organization.Kind.NGO:
        qs = qs.filter(Q(status=SurplusListing.Status.AVAILABLE) | Q(recipient_organization=org))
    else:
        qs = qs.filter(organization=org)
    return _json([_serialize_listing(x) for x in qs.order_by("-created_at")[:300]])


@transaction.atomic
@require_http_methods(["POST"])
def create_listing(request):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    data = _body(request)
    try:
        item = InventoryItem.objects.select_for_update().get(pk=data.get("item_id"), organization=org, status=InventoryItem.Status.ACTIVE)
        qty = Decimal(str(data.get("quantity")))
        start = parse_datetime(data.get("available_from", "")); end = parse_datetime(data.get("available_until", ""))
        if not start or not end: raise ValueError("A start and end pickup time are required.")
        if timezone.is_naive(start): start = timezone.make_aware(start, timezone.get_current_timezone())
        if timezone.is_naive(end): end = timezone.make_aware(end, timezone.get_current_timezone())
        reserved = SurplusListing.objects.filter(item=item,
            status__in=[SurplusListing.Status.AVAILABLE, SurplusListing.Status.REQUESTED, SurplusListing.Status.ACCEPTED]
        ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
        if qty <= 0 or item.quantity - reserved < qty:
            raise ValueError("Offer quantity must be positive and cannot exceed unreserved current stock.")
        if end <= timezone.now() or end <= start: raise ValueError("Pickup window must be in the future and end after it starts.")
        if item.expiry_date and timezone.localtime(end).date() > item.expiry_date:
            raise ValueError("Pickup availability must end on or before the item's expiry date.")
        listing = SurplusListing(organization=org, item=item, quantity=qty, pickup_location=data.get("pickup_location", ""),
            pickup_latitude=data.get("pickup_latitude") or None, pickup_longitude=data.get("pickup_longitude") or None,
            available_from=start, available_until=end, note=data.get("note", ""), created_by=request.user)
        listing.full_clean(); listing.save()
        return _json(_serialize_listing(listing), 201)
    except Exception as exc: return _error(exc)


@require_http_methods(["POST"])
def listing_action(request, pk, action):
    org = _org(request)
    if not org: return _error("Workspace access required.", 403)
    data = _body(request) or {}
    try:
        with transaction.atomic():
            listing = SurplusListing.objects.select_for_update().select_related("item", "organization", "recipient_organization").get(pk=pk)
            now = timezone.now()
            if action == "request":
                if org.kind != Organization.Kind.NGO or listing.status != SurplusListing.Status.AVAILABLE: raise ValueError("This offer is no longer available.")
                if listing.available_from and listing.available_from > now: raise ValueError("Pickup window has not started.")
                if listing.available_until and listing.available_until < now: raise ValueError("Pickup window has ended.")
                if listing.item.expiry_date and listing.item.expiry_date < timezone.localdate(): raise ValueError("This food has expired.")
                locked_item = InventoryItem.objects.select_for_update().get(
                    pk=listing.item_id, organization=listing.organization, status=InventoryItem.Status.ACTIVE)
                reserved = SurplusListing.objects.filter(item_id=listing.item_id,
                    status__in=[SurplusListing.Status.AVAILABLE, SurplusListing.Status.REQUESTED, SurplusListing.Status.ACCEPTED]
                ).exclude(pk=listing.pk).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
                if locked_item.quantity - reserved < listing.quantity:
                    raise ValueError("The donor's available stock has changed. This offer can no longer be requested.")
                listing.recipient_organization = org; listing.status = SurplusListing.Status.REQUESTED; listing.requested_at = now
            elif action == "withdraw":
                if org.kind != Organization.Kind.NGO or listing.recipient_organization_id != org.pk or listing.status != SurplusListing.Status.REQUESTED: raise ValueError("You cannot withdraw this request.")
                listing.recipient_organization = None; listing.status = SurplusListing.Status.AVAILABLE; listing.requested_at = None
            elif action == "accept":
                if org.kind != Organization.Kind.RESTAURANT or listing.organization_id != org.pk or listing.status != SurplusListing.Status.REQUESTED: raise ValueError("This request cannot be accepted.")
                listing.status = SurplusListing.Status.ACCEPTED; listing.accepted_at = now
            elif action == "cancel":
                if org.kind != Organization.Kind.RESTAURANT or listing.organization_id != org.pk or listing.status not in [SurplusListing.Status.AVAILABLE, SurplusListing.Status.REQUESTED, SurplusListing.Status.ACCEPTED]: raise ValueError("This offer cannot be cancelled.")
                listing.status = SurplusListing.Status.CANCELLED
                appt = getattr(listing, "pickup_appointment", None)
                if appt and appt.status not in [PickupAppointment.Status.COMPLETED, PickupAppointment.Status.CANCELLED]:
                    appt.status = PickupAppointment.Status.CANCELLED
                    appt.save(update_fields=["status", "updated_at"])
                    PickupScheduleEvent.objects.create(appointment=appt, actor=request.user, action="cancelled",
                        starts_at=appt.starts_at, ends_at=appt.ends_at, note="Surplus listing cancelled")
            elif action == "complete":
                if org.kind != Organization.Kind.RESTAURANT or listing.organization_id != org.pk or listing.status != SurplusListing.Status.ACCEPTED: raise ValueError("Only accepted offers can be completed.")
                item = InventoryItem.objects.select_for_update().get(pk=listing.item_id, organization=org)
                appointment = getattr(listing, "pickup_appointment", None)
                if appointment and appointment.status != PickupAppointment.Status.CONFIRMED: raise ValueError("Confirm the pickup appointment before completing the handoff.")
                if item.expiry_date and item.expiry_date < timezone.localdate(): raise ValueError("Expired inventory cannot be donated.")
                if item.quantity < listing.quantity: raise ValueError("Insufficient stock to complete this donation.")
                remaining_reserved = SurplusListing.objects.filter(item=item,
                    status__in=[SurplusListing.Status.AVAILABLE, SurplusListing.Status.REQUESTED, SurplusListing.Status.ACCEPTED]
                ).exclude(pk=listing.pk).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
                if item.quantity - listing.quantity < remaining_reserved:
                    raise ValueError("Other active surplus offers reserve part of this stock. Resolve those offers before completing this donation.")
                item.quantity -= listing.quantity; item.status = InventoryItem.Status.ACTIVE if item.quantity > 0 else InventoryItem.Status.DEPLETED
                item.save(update_fields=["quantity", "status", "updated_at"])
                create_transaction(item=item, organization=org, actor=request.user, kind=InventoryTransaction.Kind.DONATED, delta=-listing.quantity, after=item.quantity, note=f"Flutter donation completion #{listing.pk}")
                SurplusDonationLog.objects.create(organization=org, item=item, quantity=listing.quantity,
                    status=SurplusDonationLog.Status.DONATED,
                    note=f"Completed surplus listing #{listing.pk}", recorded_by=request.user)
                listing.status = SurplusListing.Status.COMPLETED; listing.completed_at = now
                if appointment:
                    appointment.status = PickupAppointment.Status.COMPLETED; appointment.save(update_fields=["status", "updated_at"])
                    PickupScheduleEvent.objects.create(appointment=appointment, actor=request.user, action="completed",
                        starts_at=appointment.starts_at, ends_at=appointment.ends_at, note="Donation handoff completed")
            else: raise ValueError("Unknown listing action.")
            listing.save()
        if action == "request":
            notify_organization(listing.organization, kind="pickup_request", title="New NGO pickup request",
                message=f"{org.name} requested {listing.quantity} {listing.item.unit} of {listing.item.name}.",
                action_url="/surplus/", listing=listing, exclude_user=request.user)
        elif action == "withdraw":
            notify_organization(listing.organization, kind="pickup_withdrawn", title="NGO pickup request withdrawn",
                message=f"The pickup request for {listing.item.name} has been withdrawn.",
                action_url="/surplus/", listing=listing, exclude_user=request.user)
        elif action == "accept":
            notify_organization(listing.recipient_organization, kind="pickup_accepted", title="Restaurant accepted your request",
                message=f"{listing.organization.name} accepted your request for {listing.item.name}.",
                action_url="/pickups/", listing=listing, exclude_user=request.user)
        elif action == "cancel" and listing.recipient_organization_id:
            notify_organization(listing.recipient_organization, kind="donation_cancelled", title="Surplus offer cancelled",
                message=f"The offer for {listing.item.name} was cancelled by the donor.",
                action_url="/ngo/", listing=listing, exclude_user=request.user)
        elif action == "complete" and listing.recipient_organization_id:
            notify_organization(listing.recipient_organization, kind="donation_completed", title="Donation handoff completed",
                message=f"The handoff for {listing.item.name} has been marked complete.",
                action_url="/ngo/", listing=listing, exclude_user=request.user)
        return _json(_serialize_listing(listing))
    except SurplusListing.DoesNotExist: return _error("Offer not found.", 404)
    except Exception as exc: return _error(exc)


@require_http_methods(["GET", "POST"])
def needs(request):
    org = _org(request, [Organization.Kind.NGO])
    if not org: return _error("NGO workspace required.", 403)
    if request.method == "GET":
        rows = NGOFoodRequirement.objects.filter(organization=org).select_related("category")
        return _json([{"id": x.pk, "category_id": x.category_id, "category": x.category.name,
                       "food_keywords": x.food_keywords, "min_quantity": float(x.min_quantity),
                       "max_quantity": float(x.max_quantity) if x.max_quantity is not None else None,
                       "unit": x.unit, "radius_km": x.radius_km, "priority": x.priority,
                       "is_active": x.is_active, "notes": x.notes} for x in rows])
    data = _body(request)
    try:
        row = NGOFoodRequirement(organization=org, category_id=data.get("category_id"),
            food_keywords=data.get("food_keywords", ""), min_quantity=Decimal(str(data.get("min_quantity", 0))),
            max_quantity=Decimal(str(data["max_quantity"])) if data.get("max_quantity") not in (None, "") else None,
            unit=data.get("unit", "kg"), radius_km=int(data.get("radius_km", 25)),
            priority=int(data.get("priority", 3)), is_active=True, notes=data.get("notes", ""))
        row.full_clean(); row.save()
        return _json({"id": row.pk, "food_keywords": row.food_keywords, "is_active": row.is_active}, 201)
    except Exception as exc: return _error(exc)


@require_http_methods(["PATCH"])
def need_update(request, pk):
    org = _org(request, [Organization.Kind.NGO])
    if not org:
        return _error("NGO workspace required.", 403)
    data = _body(request)
    if data is None:
        return _error("Invalid JSON body.")
    try:
        row = NGOFoodRequirement.objects.get(pk=pk, organization=org)
        if "category_id" in data:
            row.category_id = data.get("category_id") or None
        for field in ("food_keywords", "unit", "notes"):
            if field in data:
                setattr(row, field, data.get(field) or "")
        if "min_quantity" in data:
            row.min_quantity = Decimal(str(data.get("min_quantity") or 0))
        if "max_quantity" in data:
            row.max_quantity = Decimal(str(data["max_quantity"])) if data.get("max_quantity") not in (None, "") else None
        if "radius_km" in data:
            row.radius_km = int(data.get("radius_km") or 25)
        if "priority" in data:
            row.priority = int(data.get("priority") or 3)
        if "is_active" in data:
            row.is_active = bool(data.get("is_active"))
        row.full_clean()
        row.save()
        return _json({"id": row.pk, "food_keywords": row.food_keywords, "is_active": row.is_active, "priority": row.priority})
    except NGOFoodRequirement.DoesNotExist:
        return _error("Need not found.", 404)
    except Exception as exc:
        return _error(exc)


@require_http_methods(["POST"])
def need_toggle(request, pk):
    org = _org(request, [Organization.Kind.NGO])
    if not org: return _error("NGO workspace required.", 403)
    try:
        row = NGOFoodRequirement.objects.get(pk=pk, organization=org); row.is_active = not row.is_active; row.save()
        return _json({"id": row.pk, "is_active": row.is_active})
    except NGOFoodRequirement.DoesNotExist: return _error("Need not found.", 404)


@require_http_methods(["GET"])
def pickups(request):
    org = _org(request)
    if not org: return _error("Workspace access required.", 403)
    qs = PickupAppointment.objects.filter(Q(donor_organization=org) | Q(recipient_organization=org)).select_related("listing__item", "donor_organization", "recipient_organization", "proposed_by").prefetch_related("events")
    start = parse_datetime(request.GET.get("start", "")) if request.GET.get("start") else None
    end = parse_datetime(request.GET.get("end", "")) if request.GET.get("end") else None
    if start: qs = qs.filter(ends_at__gte=start)
    if end: qs = qs.filter(starts_at__lte=end)
    return _json([_serialize_pickup(x) for x in qs.order_by("starts_at")[:300]])


@transaction.atomic
@require_http_methods(["POST"])
def pickup_propose(request, listing_id):
    org = _org(request)
    if not org: return _error("Workspace access required.", 403)
    data = _body(request)
    try:
        listing = SurplusListing.objects.select_related("organization", "recipient_organization", "item").get(pk=listing_id)
        if listing.status != SurplusListing.Status.ACCEPTED or org.pk not in (listing.organization_id, listing.recipient_organization_id):
            raise ValueError("Only the donor and recipient of an accepted offer can schedule pickup.")
        start = parse_datetime(data.get("starts_at", "")); end = parse_datetime(data.get("ends_at", ""))
        if not start or not end: raise ValueError("Start and end time are required.")
        if timezone.is_naive(start): start = timezone.make_aware(start, timezone.get_current_timezone())
        if timezone.is_naive(end): end = timezone.make_aware(end, timezone.get_current_timezone())
        if start <= timezone.now() or end <= start: raise ValueError("Choose a future time window.")
        if listing.available_from and start < listing.available_from: raise ValueError("Pickup is outside the offer window.")
        if listing.available_until and end > listing.available_until: raise ValueError("Pickup is outside the offer window.")
        if listing.item.expiry_date and timezone.localtime(end).date() > listing.item.expiry_date:
            raise ValueError("Pickup must finish on or before the item's expiry date.")
        organization_ids = [listing.organization_id, listing.recipient_organization_id]
        other = PickupAppointment.objects.filter(status__in=[PickupAppointment.Status.PROPOSED, PickupAppointment.Status.CONFIRMED]).filter(
            Q(donor_organization_id__in=organization_ids) | Q(recipient_organization_id__in=organization_ids)
        ).filter(starts_at__lt=end, ends_at__gt=start).exclude(listing_id=listing.pk)
        if other.exists(): raise ValueError("This time conflicts with another pickup appointment.")
        appt = PickupAppointment.objects.filter(listing=listing).first()
        created = appt is None
        if appt is None:
            appt = PickupAppointment(listing=listing)
        appt.donor_organization = listing.organization
        appt.recipient_organization = listing.recipient_organization
        appt.starts_at = start
        appt.ends_at = end
        appt.status = PickupAppointment.Status.PROPOSED
        appt.proposed_by = request.user
        appt.confirmed_by = None
        appt.confirmed_at = None
        appt.note = data.get("note", "")
        appt.full_clean()
        appt.save()
        PickupScheduleEvent.objects.create(appointment=appt, actor=request.user, action="proposed" if created else "rescheduled", starts_at=start, ends_at=end, note=appt.note)
        counterpart = listing.recipient_organization if org.pk == listing.organization_id else listing.organization
        notify_organization(counterpart, kind="pickup_proposed", title="Pickup time needs confirmation",
            message=f"{org.name} proposed a pickup time for {listing.item.name}.",
            action_url="/pickups/", listing=listing, appointment=appt, exclude_user=request.user)
        return _json(_serialize_pickup(appt), 201 if created else 200)
    except Exception as exc: return _error(exc)


@transaction.atomic
@require_http_methods(["POST"])
def pickup_action(request, pk, action):
    org = _org(request)
    if not org: return _error("Workspace access required.", 403)
    try:
        appt = PickupAppointment.objects.select_related("listing__item", "donor_organization", "recipient_organization").get(pk=pk)
        if org.pk not in (appt.donor_organization_id, appt.recipient_organization_id): return _error("Not a participant in this pickup.", 403)
        if action == "confirm":
            if appt.status != PickupAppointment.Status.PROPOSED:
                raise ValueError("This pickup is no longer awaiting confirmation.")
            if appt.proposed_by_id and appt.proposed_by.organization_id == org.pk:
                raise ValueError("The organisation that proposed this slot cannot confirm it on behalf of the other organisation.")
            appt.status = PickupAppointment.Status.CONFIRMED; appt.confirmed_by = request.user; appt.confirmed_at = timezone.now()
        elif action == "cancel":
            if appt.status in [PickupAppointment.Status.COMPLETED, PickupAppointment.Status.CANCELLED]: raise ValueError("This pickup cannot be cancelled.")
            appt.status = PickupAppointment.Status.CANCELLED
        else: return _error("Unknown pickup action.")
        appt.save()
        PickupScheduleEvent.objects.create(appointment=appt, actor=request.user, action=action, starts_at=appt.starts_at, ends_at=appt.ends_at, note="")
        counterpart = appt.recipient_organization if org.pk == appt.donor_organization_id else appt.donor_organization
        notify_organization(counterpart, kind=f"pickup_{action}", title=f"Pickup {action}",
            message=f"The pickup for {appt.listing.item.name} was {action}.",
            action_url="/pickups/", listing=appt.listing, appointment=appt, exclude_user=request.user)
        return _json(_serialize_pickup(appt))
    except PickupAppointment.DoesNotExist: return _error("Pickup not found.", 404)
    except Exception as exc: return _error(exc)


@require_http_methods(["GET", "POST"])
def purchases(request):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    if request.method == "GET":
        rows = PurchaseCommitment.objects.filter(organization=org).select_related("item")
        return _json([{"id": x.pk, "item_id": x.item_id, "item": x.item.name, "quantity": float(x.quantity),
                       "unit": x.item.unit, "expected_delivery_date": x.expected_delivery_date.isoformat(),
                       "reference": x.reference, "note": x.note, "status": x.status} for x in rows])
    data = _body(request)
    try:
        item = InventoryItem.objects.get(pk=data.get("item_id"), organization=org)
        row = PurchaseCommitment(organization=org, item=item, quantity=Decimal(str(data.get("quantity"))),
            expected_delivery_date=parse_date(data.get("expected_delivery_date")), reference=data.get("reference", ""),
            note=data.get("note", ""), created_by=request.user)
        row.full_clean(); row.save()
        return _json({"id": row.pk, "status": row.status}, 201)
    except Exception as exc: return _error(exc)


@transaction.atomic
@require_http_methods(["POST"])
def purchase_action(request, pk, action):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    try:
        row = PurchaseCommitment.objects.select_related("item").get(pk=pk, organization=org)
        if row.status != PurchaseCommitment.Status.PENDING: raise ValueError("This commitment is already closed.")
        if action == "receive":
            item = InventoryItem.objects.select_for_update().get(pk=row.item_id, organization=org)
            item.quantity += row.quantity; item.status = InventoryItem.Status.ACTIVE
            item.save(update_fields=["quantity", "status", "updated_at"])
            create_transaction(item=item, organization=org, actor=request.user, kind=InventoryTransaction.Kind.RECEIVED, delta=row.quantity, after=item.quantity, note=f"Purchase commitment #{row.pk} received")
            row.status = PurchaseCommitment.Status.RECEIVED; row.received_by = request.user; row.received_at = timezone.now()
        elif action == "cancel": row.status = PurchaseCommitment.Status.CANCELLED
        else: return _error("Unknown purchase action.")
        row.save()
        return _json({"id": row.pk, "status": row.status})
    except PurchaseCommitment.DoesNotExist: return _error("Commitment not found.", 404)
    except Exception as exc: return _error(exc)


@require_http_methods(["GET", "POST"])
def feedback(request):
    org = _org(request)
    if not org: return _error("Workspace access required.", 403)
    if request.method == "GET":
        qs = DonationFeedback.objects.filter(donor_organization=org, moderation_status=DonationFeedback.ModerationStatus.PUBLISHED) if org.kind == Organization.Kind.RESTAURANT else DonationFeedback.objects.filter(recipient_organization=org)
        return _json([{"id": x.pk, "listing_id": x.listing_id, "food": x.listing.item.name,
                       "overall_rating": x.overall_rating, "taste_rating": x.taste_rating,
                       "food_condition_rating": x.food_condition_rating, "packaging_rating": x.packaging_rating,
                       "pickup_experience_rating": x.pickup_experience_rating, "comment": x.comment,
                       "moderation_status": x.moderation_status} for x in qs.select_related("listing__item")])
    if org.kind != Organization.Kind.NGO: return _error("Only NGOs can submit donation feedback.", 403)
    data = _body(request)
    try:
        listing = SurplusListing.objects.get(pk=data.get("listing_id"), recipient_organization=org, status=SurplusListing.Status.COMPLETED)
        fields = ["food_condition_rating", "taste_rating", "packaging_rating", "pickup_experience_rating", "overall_rating"]
        values = {k: int(data.get(k, 0)) for k in fields}
        if any(v < 1 or v > 5 for v in values.values()): raise ValueError("All ratings must be from 1 to 5.")
        row = DonationFeedback(listing=listing, donor_organization=listing.organization,
            recipient_organization=org, submitted_by=request.user, **values,
            would_recommend=bool(data.get("would_recommend", True)),
            needs_follow_up=bool(data.get("needs_follow_up", False)),
            comment=data.get("comment", "")[:800])
        row.full_clean()
        row.save()
        return _json({"id": row.pk, "moderation_status": row.moderation_status}, 201)
    except Exception as exc: return _error(exc)


@require_http_methods(["GET"])
def alerts(request):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    items = InventoryItem.objects.filter(organization=org, status=InventoryItem.Status.ACTIVE).select_related("category")
    rows = []
    for item in items:
        if item.expiry_state in ("expired", "expiring") or item.quantity <= item.reorder_level:
            rows.append({"item_id": item.pk, "item": item.name, "quantity": float(item.quantity), "unit": item.unit,
                         "expiry_date": item.expiry_date.isoformat() if item.expiry_date else None,
                         "expiry_state": item.expiry_state, "low_stock": item.quantity <= item.reorder_level})
    return _json(rows)


@require_http_methods(["GET", "POST"])
def notifications(request):
    user = _user(request)
    if not user: return _error("Authentication required.", 401)
    qs = PlatformNotification.objects.filter(user=user)
    if request.method == "GET":
        return _json([{"id": x.pk, "title": x.title, "message": x.message, "kind": x.kind,
                       "read": x.read_at is not None, "created_at": x.created_at.isoformat(),
                       "action_url": x.action_url} for x in qs.order_by("-created_at")[:100]])
    data = _body(request) or {}
    if data.get("action") == "read_all":
        qs.filter(read_at__isnull=True).update(read_at=timezone.now())
    elif data.get("id"):
        qs.filter(pk=data["id"], read_at__isnull=True).update(read_at=timezone.now())
    else: return _error("Specify a notification id or read_all action.")
    return _json({"ok": True})


@require_http_methods(["GET", "POST"])
def historical(request):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    if request.method == "GET":
        qs = HistoricalRecord.objects.filter(organization=org).select_related("item")
        return _json([{"id": x.pk, "item_id": x.item_id, "item": x.item.name, "record_type": x.record_type,
                       "record_date": x.record_date.isoformat(), "quantity": float(x.quantity), "unit": x.unit,
                       "reference": x.reference, "source": x.source, "notes": x.notes} for x in qs[:500]])
    data = _body(request)
    try:
        item = InventoryItem.objects.get(pk=data.get("item_id"), organization=org)
        row = HistoricalRecord(organization=org, item=item, record_type=data.get("record_type"),
            record_date=parse_date(data.get("record_date")), quantity=Decimal(str(data.get("quantity"))),
            unit=data.get("unit", item.unit), reference=data.get("reference", ""), unit_price=data.get("unit_price") or None,
            waste_reason=data.get("waste_reason", ""), notes=data.get("notes", ""), created_by=request.user)
        row.full_clean(); row.save()
        return _json({"id": row.pk}, 201)
    except Exception as exc: return _error(exc)



@require_http_methods(["GET"])
def analytics(request):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org:
        return _error("Restaurant workspace required.", 403)

    def safe_float(value):
        return float(value) if value is not None else None

    runs = (
        ForecastRun.objects
        .filter(organization=org)
        .select_related("item")
        .prefetch_related("points")[:50]
    )

    rows = []

    for r in runs:
        # Reverse OneToOne descriptors raise the related model's DoesNotExist
        # when an older/partially persisted run has no risk or reorder row.
        # Treat those optional outputs as absent instead of failing the entire list.
        try:
            risk = r.risk_assessment
        except WasteRiskAssessment.DoesNotExist:
            risk = None
        try:
            reorder = r.reorder_recommendation
        except ReorderRecommendation.DoesNotExist:
            reorder = None

        rows.append({
            "id": r.pk,
            "item": r.item.name,
            "item_id": r.item_id,
            "model": r.model_name,
            "horizon_days": r.horizon_days,
            "created_at": r.created_at.isoformat(),
            "metrics": r.validation_metrics,

            "risk": (
                {
                    "assessable": risk.assessable,
                    "risk_level": risk.risk_level,
                    "risk_score": safe_float(risk.risk_score),
                    "projected_surplus_quantity": safe_float(
                        risk.projected_surplus_quantity
                    ),
                    "reason_codes": risk.reason_codes,
                }
                if risk else None
            ),

            "reorder": (
                {
                    "suggested_quantity": safe_float(
                        reorder.suggested_quantity
                    ),
                    "warnings": reorder.warnings,
                }
                if reorder else None
            ),

            "points": [
                {
                    "date": p.forecast_date.isoformat(),
                    "predicted": safe_float(p.predicted_quantity),
                    "lower": safe_float(p.lower_quantity),
                    "upper": safe_float(p.upper_quantity),
                    "unit": p.unit,
                }
                for p in r.points.all()
            ],
        })

    return _json(rows)


@require_http_methods(["POST"])
def generate_forecast(request):
    org = _org(request, [Organization.Kind.RESTAURANT])
    if not org: return _error("Restaurant workspace required.", 403)
    data = _body(request)
    try:
        item = InventoryItem.objects.get(pk=data.get("item_id"), organization=org, status=InventoryItem.Status.ACTIVE)
        horizon = int(data.get("horizon_days", 14))
        if horizon not in (7, 14, 28): raise ValueError("Choose a 7, 14 or 28 day forecast horizon.")
        model = data.get("model", "auto")
        health = get_ml_health()
        available = health.get("optional_models", {})
        if model == "prophet" and not available.get("prophet"): raise ValueError("Prophet is not available in the ML service.")
        if model == "lstm" and not available.get("lstm"): raise ValueError("LSTM is not available in the ML service.")
        run = run_item_analysis(organization=org, item=item, actor=request.user,
            horizon_days=horizon, model=model, assume_missing_zero=bool(data.get("assume_missing_zero", False)))
        return _json({"id": run.pk, "item": item.name, "model": run.model_name,
                      "horizon_days": run.horizon_days, "created_at": run.created_at.isoformat(),
                      "metrics": run.validation_metrics}, 201)
    except InventoryItem.DoesNotExist: return _error("Active inventory item not found.", 404)
    except MLServiceError as exc: return _error(exc, 502)
    except Exception as exc: return _error(exc)


@require_http_methods(["GET"])
def admin_overview(request):
    user = _user(request)
    if not user or not user.is_superuser: return _error("Platform administrator access required.", 403)
    from apps.accounts.models import User
    return _json({"organizations": Organization.objects.count(), "users": User.objects.count(),
                  "inventory_items": InventoryItem.objects.count(), "surplus_listings": SurplusListing.objects.count(),
                  "pending_feedback": DonationFeedback.objects.filter(moderation_status="pending").count()})


def _require_admin(request):
    user = _user(request)
    if not user or not user.is_superuser:
        return None
    return user


@require_http_methods(["GET"])
def admin_organizations(request):
    if not _require_admin(request):
        return _error("Platform administrator access required.", 403)
    from django.db.models import Count
    rows = Organization.objects.annotate(
        users_count=Count("users", distinct=True),
        items_count=Count("inventory_items", distinct=True),
        listing_count=Count("surplus_listings", distinct=True),
    ).order_by("name")
    return _json([{
        "id": org.pk, "name": org.name, "slug": org.slug, "kind": org.kind,
        "address": org.address, "city": org.city, "state": org.state,
        "postal_code": org.postal_code, "contact_phone": org.contact_phone,
        "latitude": float(org.latitude) if org.latitude is not None else None,
        "longitude": float(org.longitude) if org.longitude is not None else None,
        "users_count": org.users_count, "items_count": org.items_count,
        "listing_count": org.listing_count,
        "created_at": org.created_at.isoformat(),
    } for org in rows])


@csrf_protect
@require_http_methods(["POST"])
def admin_delete_organization(request, pk):
    if not _require_admin(request):
        return _error("Platform administrator access required.", 403)
    from apps.accounts.views import purge_organization
    data = _body(request) or {}
    try:
        org = Organization.objects.get(pk=pk)
    except Organization.DoesNotExist:
        return _error("Organization not found.", 404)
    if str(data.get("confirm_name", "")).strip() != org.name:
        return _error("Type the organization name exactly to confirm deletion.")
    try:
        name = org.name
        purge_organization(org)
    except Exception as exc:
        return _error(exc)
    return _json({"ok": True, "deleted": name})


@require_http_methods(["GET"])
def admin_feedback(request):
    if not _require_admin(request):
        return _error("Platform administrator access required.", 403)
    rows = DonationFeedback.objects.select_related(
        "listing__item", "donor_organization", "recipient_organization", "submitted_by",
    ).order_by("-created_at")[:200]
    return _json([{
        "id": row.pk, "food": row.listing.item.name,
        "donor": row.donor_organization.name, "recipient": row.recipient_organization.name,
        "submitted_by": row.submitted_by.username if row.submitted_by_id else None,
        "overall_rating": row.overall_rating, "taste_rating": row.taste_rating,
        "food_condition_rating": row.food_condition_rating, "packaging_rating": row.packaging_rating,
        "pickup_experience_rating": row.pickup_experience_rating, "comment": row.comment,
        "would_recommend": row.would_recommend, "needs_follow_up": row.needs_follow_up,
        "moderation_status": row.moderation_status, "moderation_note": row.moderation_note,
        "created_at": row.created_at.isoformat(),
    } for row in rows])


@csrf_protect
@require_http_methods(["POST"])
def admin_moderate_feedback(request, pk):
    if not _require_admin(request):
        return _error("Platform administrator access required.", 403)
    data = _body(request) or {}
    action = str(data.get("action", "")).strip().lower()
    if action not in {"publish", "hide"}:
        return _error("Choose publish or hide to moderate this review.")
    try:
        row = DonationFeedback.objects.get(pk=pk)
    except DonationFeedback.DoesNotExist:
        return _error("Feedback not found.", 404)
    row.moderation_status = (
        DonationFeedback.ModerationStatus.PUBLISHED if action == "publish" else DonationFeedback.ModerationStatus.HIDDEN
    )
    row.moderation_note = str(data.get("moderation_note", "")).strip()[:240]
    row.moderated_by = request.user
    row.moderated_at = timezone.now()
    row.save(update_fields=["moderation_status", "moderation_note", "moderated_by", "moderated_at", "updated_at"])
    return _json({"id": row.pk, "moderation_status": row.moderation_status})
