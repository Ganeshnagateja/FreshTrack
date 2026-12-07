"""Read-only JSON endpoints for the React business, NGO and impact dashboards."""

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F
from django.http import JsonResponse, HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.accounts.models import Organization
from .models import (
    InventoryItem,
    NGOFoodRequirement,
    PickupAppointment,
    PlatformNotification,
    SurplusListing,
    WasteRiskAssessment,
)


def _q(value, places="0.1"):
    return float(Decimal(value).quantize(Decimal(places), rounding=ROUND_HALF_UP))


def _impact_payload(days=180):
    now = timezone.now()
    start = now - timedelta(days=days)
    listings = list(
        SurplusListing.objects.filter(
            status=SurplusListing.Status.COMPLETED,
            completed_at__gte=start,
            completed_at__isnull=False,
        ).select_related("item", "organization", "recipient_organization")
    )
    food_kg = Decimal("0")
    non_weighted = 0
    month_bins = {}
    donors, recipients = set(), set()
    for listing in listings:
        unit = listing.item.unit
        quantity = Decimal(listing.quantity)
        if unit == "kg":
            food_kg += quantity
        elif unit == "g":
            food_kg += quantity / Decimal("1000")
        else:
            non_weighted += 1
        donors.add(listing.organization_id)
        if listing.recipient_organization_id:
            recipients.add(listing.recipient_organization_id)
        completed = timezone.localtime(listing.completed_at)
        key = completed.strftime("%b %Y")
        month_bins.setdefault((completed.year, completed.month, key), Decimal("0"))
        if unit == "kg":
            month_bins[(completed.year, completed.month, key)] += quantity
        elif unit == "g":
            month_bins[(completed.year, completed.month, key)] += quantity / Decimal("1000")

    co2_factor = Decimal(str(getattr(settings, "FRESHTRACK_CO2E_KG_PER_KG_FOOD", 2.5)))
    meal_kg = Decimal(str(getattr(settings, "FRESHTRACK_MEAL_KG", 0.5)))
    months = [
        {"label": key[2], "food_kg": _q(amount), "donations": sum(
            1 for item in listings if timezone.localtime(item.completed_at).year == key[0] and timezone.localtime(item.completed_at).month == key[1]
        )}
        for key, amount in sorted(month_bins.items())
    ]
    return {
        "period_days": days,
        "donations_completed": len(listings),
        "food_kg_diverted": _q(food_kg),
        "estimated_meals": int((food_kg / meal_kg).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if meal_kg > 0 else 0,
        "estimated_co2e_kg": _q(food_kg * co2_factor),
        "participating_donors": len(donors),
        "recipient_organizations": len(recipients),
        "unconverted_donations": non_weighted,
        "monthly": months,
        "methodology": {
            "food_weight": "Only donation quantities recorded in kg or g are converted to kilograms. Pieces, boxes, packs and volume units are excluded until item-specific weights are configured.",
            "meals": f"Estimated using {meal_kg} kg of recovered food per meal; this is a planning assumption, not a count of meals served.",
            "co2e": f"Estimated using {co2_factor} kg CO2e per kg of recovered food; replace this configurable planning factor with a locally validated lifecycle factor before reporting externally.",
        },
    }


def _month_label(dt):
    return timezone.localtime(dt).strftime("%d %b, %I:%M %p")


@login_required
@require_GET
def business_summary(request):
    organization = getattr(request.user, "organization", None)
    if not organization or organization.kind != Organization.Kind.RESTAURANT:
        return HttpResponseForbidden("Restaurant workspace required.")
    today = timezone.localdate()
    items = InventoryItem.objects.filter(organization=organization).exclude(status=InventoryItem.Status.DISCARDED).select_related("category")
    active = items.filter(status=InventoryItem.Status.ACTIVE)
    item_rows = list(active.order_by("expiry_date", "name")[:8])
    expiring_count = sum(1 for item in active if item.expiry_state == "expiring")
    expired_count = sum(1 for item in active if item.expiry_state == "expired")
    low_stock_count = active.filter(quantity__lte=F("reorder_level")).count()
    listings = SurplusListing.objects.filter(organization=organization)
    from .marketplace_views import _available_listings
    currently_available_surplus = _available_listings().filter(organization=organization).count()
    appointments = PickupAppointment.objects.filter(
        donor_organization=organization,
        status__in=[PickupAppointment.Status.PROPOSED, PickupAppointment.Status.CONFIRMED],
        starts_at__gte=timezone.now(),
    ).select_related("listing__item", "recipient_organization").order_by("starts_at")[:5]
    donation_count = listings.filter(status=SurplusListing.Status.COMPLETED).count()
    risk_counts = {"critical": 0, "high": 0, "moderate": 0, "low": 0, "unknown": 0}
    seen_items = set()
    latest_risks = WasteRiskAssessment.objects.filter(item__organization=organization).select_related("item").order_by("item_id", "-created_at")
    for assessment in latest_risks:
        if assessment.item_id in seen_items:
            continue
        seen_items.add(assessment.item_id)
        key = assessment.risk_level if assessment.assessable else "unknown"
        risk_counts[key] = risk_counts.get(key, 0) + 1
    recent_donations = listings.filter(status=SurplusListing.Status.COMPLETED).select_related("item", "recipient_organization").order_by("-completed_at")[:6]
    stock_health = [{
        "name": item.name,
        "category": item.category.name,
        "quantity": float(item.quantity),
        "unit": item.unit,
        "expiry": item.expiry_date.isoformat() if item.expiry_date else None,
        "days_to_expiry": item.days_until_expiry,
        "state": item.expiry_state,
    } for item in item_rows]
    return JsonResponse({
        "role": "business",
        "summary": {
            "tracked_items": items.count(),
            "expiring_soon": expiring_count,
            "expired": expired_count,
            "low_stock": low_stock_count,
            "active_surplus": currently_available_surplus,
            "requests_waiting": listings.filter(status=SurplusListing.Status.REQUESTED).count(),
            "completed_donations": donation_count,
        },
        "stock_health": stock_health,
        "waste_risk": [{"label": label.title(), "value": risk_counts[key], "key": key} for key, label in [("critical", "Critical"), ("high", "High"), ("moderate", "Moderate"), ("low", "Low"), ("unknown", "Not assessable")]],
        "donation_tracker": [{"id": item.pk, "food": item.item.name, "quantity": float(item.quantity), "unit": item.item.unit, "recipient": item.recipient_organization.name if item.recipient_organization_id else "Recipient not recorded", "completed_at": timezone.localtime(item.completed_at).strftime("%d %b %Y") if item.completed_at else "—"} for item in recent_donations],
        "upcoming_pickups": [{
            "id": item.pk,
            "food": item.listing.item.name,
            "ngo": item.recipient_organization.name,
            "starts_at": _month_label(item.starts_at),
            "status": item.get_status_display(),
        } for item in appointments],
        "impact": _impact_payload(180),
        "links": {"inventory": "/inventory/", "forecast": "/analytics/", "surplus": "/surplus/", "impact": "/impact/", "pickups": "/pickups/"},
    })


@login_required
@require_GET
def ngo_summary(request):
    organization = getattr(request.user, "organization", None)
    if not organization or organization.kind != Organization.Kind.NGO:
        return HttpResponseForbidden("NGO workspace required.")
    from .marketplace_views import _available_listings
    from .matching import rank_listings_for_ngo

    available = _available_listings()
    matches = rank_listings_for_ngo(available, organization, limit=8)
    requests = SurplusListing.objects.filter(
        recipient_organization=organization,
        status__in=[SurplusListing.Status.REQUESTED, SurplusListing.Status.ACCEPTED],
    ).select_related("item", "organization")
    appointments = PickupAppointment.objects.filter(
        recipient_organization=organization,
        status__in=[PickupAppointment.Status.PROPOSED, PickupAppointment.Status.CONFIRMED],
        starts_at__gte=timezone.now(),
    ).select_related("listing__item", "donor_organization").order_by("starts_at")[:5]
    pickup_history = PickupAppointment.objects.filter(
        recipient_organization=organization,
        status=PickupAppointment.Status.COMPLETED,
    ).select_related("listing__item", "donor_organization").order_by("-updated_at")[:6]
    completed = SurplusListing.objects.filter(recipient_organization=organization, status=SurplusListing.Status.COMPLETED).select_related("item")
    received_kg = Decimal("0")
    for donation in completed:
        if donation.item.unit == "kg":
            received_kg += Decimal(donation.quantity)
        elif donation.item.unit == "g":
            received_kg += Decimal(donation.quantity) / Decimal("1000")
    meal_kg = Decimal(str(getattr(settings, "FRESHTRACK_MEAL_KG", 0.5)))
    match_rows = [{
        "id": item.pk,
        "food": item.item.name,
        "category": item.item.category.name,
        "quantity": float(item.quantity),
        "unit": item.item.unit,
        "donor": item.organization.name,
        "pickup_location": item.pickup_location,
        "availability_from": _month_label(item.available_from) if item.available_from else "Available now",
        "availability_until": _month_label(item.available_until) if item.available_until else "No end time set",
        "expiry": item.item.expiry_date.isoformat() if item.item.expiry_date else None,
        "match_score": item.match_score,
        "distance_km": item.match_distance_km,
        "reasons": item.match_reasons,
        "request_url": f"/ngo/listings/{item.pk}/request/",
    } for item in matches]
    return JsonResponse({
        "role": "ngo",
        "summary": {
            "available_offers": available.count(),
            "ranked_matches": len(match_rows),
            "open_requests": requests.count(),
            "upcoming_pickups": appointments.count(),
            "received_donations": completed.count(),
            "active_needs": NGOFoodRequirement.objects.filter(organization=organization, is_active=True).count(),
            "received_food_kg": _q(received_kg),
            "estimated_beneficiary_meals": int((received_kg / meal_kg).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if meal_kg > 0 else 0,
        },
        "matches": match_rows,
        "upcoming_pickups": [{
            "id": item.pk,
            "food": item.listing.item.name,
            "donor": item.donor_organization.name,
            "starts_at": _month_label(item.starts_at),
            "status": item.get_status_display(),
        } for item in appointments],
        "pickup_history": [{
            "id": item.pk,
            "food": item.listing.item.name,
            "donor": item.donor_organization.name,
            "completed_at": _month_label(item.updated_at),
            "quantity": float(item.listing.quantity),
            "unit": item.listing.item.unit,
        } for item in pickup_history],
        "impact": _impact_payload(180),
        "links": {"needs": "/ngo/needs/", "donations": "/ngo/", "pickups": "/pickups/", "impact": "/impact/"},
    })


@login_required
@require_GET
def impact_summary(request):
    organization = getattr(request.user, "organization", None)
    if not organization and not request.user.is_superuser:
        return HttpResponseForbidden("Workspace required.")
    try:
        days = int(request.GET.get("days", "180"))
    except ValueError:
        days = 180
    if days not in {30, 90, 180, 365}:
        days = 180
    return JsonResponse(_impact_payload(days))


@login_required
@require_GET
def notification_summary(request):
    notifications = PlatformNotification.objects.filter(user=request.user)
    rows = list(notifications[:8])
    return JsonResponse({
        "unread_count": notifications.filter(read_at__isnull=True).count(),
        "notifications": [{
            "id": item.pk,
            "title": item.title,
            "message": item.message,
            "created_at": _month_label(item.created_at),
            "read": item.read_at is not None,
            "url": item.action_url or "/notifications/",
        } for item in rows],
    })


@require_GET
def application_health(request):
    """Unauthenticated liveness endpoint for reverse proxies and container health checks."""
    return JsonResponse({"status": "ok", "service": "freshtrack-web"})
