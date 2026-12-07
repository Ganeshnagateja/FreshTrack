"""Explainable, rule-based surplus-to-NGO matching.

The matcher does not place requests automatically. It ranks open offers by food
compatibility, quantity fit, and donor proximity, then exposes the reasons so an
NGO can decide whether to request a pickup.
"""

from math import atan2, cos, radians, sin, sqrt

from .models import NGOFoodRequirement


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance between two coordinates, in kilometres."""
    radius = 6371.0088
    p1, p2 = radians(float(lat1)), radians(float(lat2))
    dlat = radians(float(lat2) - float(lat1))
    dlon = radians(float(lon2) - float(lon1))
    a = sin(dlat / 2) ** 2 + cos(p1) * cos(p2) * sin(dlon / 2) ** 2
    return 2 * radius * atan2(sqrt(a), sqrt(max(0.0, 1 - a)))


def _food_score(listing, requirement):
    item = listing.item
    text = " ".join([item.name or "", item.category.name or "", listing.note or ""]).lower()
    if requirement.category_id and requirement.category_id == item.category_id:
        return 1.0, "Food category matches your requirement"
    keywords = [word.strip().lower() for word in (requirement.food_keywords or "").split(",") if word.strip()]
    matched = [word for word in keywords if word in text]
    if matched:
        return 0.88, "Food matches: " + ", ".join(matched[:3])
    if requirement.category_id or keywords:
        return 0.0, "Food type does not match this requirement"
    return 0.55, "General food offer; no category preference was set"


def _quantity_score(listing, requirement):
    if listing.item.unit != requirement.unit:
        return 0.45, "Quantity unit differs from your requirement; verify before requesting"
    qty = float(listing.quantity)
    minimum = float(requirement.min_quantity or 0)
    maximum = float(requirement.max_quantity) if requirement.max_quantity is not None else None
    if qty < minimum:
        return 0.10, f"Offer is below your minimum of {minimum:g} {requirement.unit}"
    if maximum is not None and qty > maximum:
        return 0.72, f"Offer exceeds your preferred maximum of {maximum:g} {requirement.unit}"
    return 1.0, "Available quantity fits your requested range"


def _distance_score(ngo, listing, radius_km):
    pickup_latitude = listing.pickup_latitude if listing.pickup_latitude is not None else listing.organization.latitude
    pickup_longitude = listing.pickup_longitude if listing.pickup_longitude is not None else listing.organization.longitude
    if ngo.latitude is None or ngo.longitude is None or pickup_latitude is None or pickup_longitude is None:
        return 0.5, None, "Distance unavailable — add NGO and pickup coordinates for proximity ranking"
    distance = haversine_km(ngo.latitude, ngo.longitude, pickup_latitude, pickup_longitude)
    radius = max(1, int(radius_km or 25))
    if distance > radius:
        return 0.0, round(distance, 1), f"{distance:.1f} km away; outside your {radius} km radius"
    score = max(0.25, 1 - (distance / radius))
    return score, round(distance, 1), f"{distance:.1f} km away; within your {radius} km radius"


def score_listing_for_ngo(listing, ngo, requirements=None):
    if requirements is None:
        requirements = list(
            NGOFoodRequirement.objects.filter(organization=ngo, is_active=True).select_related("category")
        )
    if requirements:
        candidates = []
        for requirement in requirements:
            food, food_reason = _food_score(listing, requirement)
            if food <= 0:
                continue
            qty, qty_reason = _quantity_score(listing, requirement)
            distance, km, distance_reason = _distance_score(ngo, listing, requirement.radius_km)
            if distance <= 0:
                continue
            # A quantity unit mismatch remains visible as a lower-confidence match.
            score = (food * 0.45 + qty * 0.25 + distance * 0.30) * 100
            candidates.append({
                "score": round(score),
                "distance_km": km,
                "reasons": [food_reason, qty_reason, distance_reason],
                "requirement": requirement,
                "is_location_verified": km is not None,
            })
        if candidates:
            return max(candidates, key=lambda result: (result["score"], -result["requirement"].priority))
        return None

    # No saved needs yet: still surface offers, with neutral food/quantity weights.
    distance, km, distance_reason = _distance_score(ngo, listing, 50)
    if distance <= 0:
        return None
    score = (0.55 * 0.45 + 0.65 * 0.25 + distance * 0.30) * 100
    return {
        "score": round(score),
        "distance_km": km,
        "reasons": [
            "General recommendation — add food needs for more precise matching",
            "Review unit and quantity before requesting",
            distance_reason,
        ],
        "requirement": None,
        "is_location_verified": km is not None,
    }


def rank_listings_for_ngo(queryset, ngo, limit=20):
    requirements = list(NGOFoodRequirement.objects.filter(organization=ngo, is_active=True).select_related("category"))
    ranked = []
    for listing in queryset:
        match = score_listing_for_ngo(listing, ngo, requirements=requirements)
        if not match:
            continue
        listing.match_score = match["score"]
        listing.match_distance_km = match["distance_km"]
        listing.match_reasons = match["reasons"]
        listing.match_location_verified = match["is_location_verified"]
        ranked.append(listing)
    return sorted(ranked, key=lambda item: (-item.match_score, item.available_until is None, item.available_until))[:limit]
