from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.decorators import ngo_required, tenant_required
from apps.accounts.models import Organization
from .forms import DonationFeedbackForm, PurchaseCommitmentForm, SurplusListingForm
from .models import (
    DonationFeedback,
    HistoricalRecord,
    NGOFoodRequirement,
    PickupAppointment,
    PickupScheduleEvent,
    InventoryItem,
    InventoryTransaction,
    PurchaseCommitment,
    SurplusDonationLog,
    SurplusListing,
)
from .services import create_transaction
from .matching import rank_listings_for_ngo, score_listing_for_ngo
from .notifications import notify_organization


ACTIVE_LISTING_STATUSES = [
    SurplusListing.Status.AVAILABLE,
    SurplusListing.Status.REQUESTED,
    SurplusListing.Status.ACCEPTED,
]


def _with_donor_quality(queryset):
    """Annotate a listing queryset with published, donation-verified donor ratings."""
    published = Q(
        organization__donation_feedback_received__moderation_status=DonationFeedback.ModerationStatus.PUBLISHED
    )
    return queryset.annotate(
        donor_rating=Avg(
            "organization__donation_feedback_received__overall_rating",
            filter=published,
        ),
        donor_review_count=Count(
            "organization__donation_feedback_received__pk",
            filter=published,
            distinct=True,
        ),
    )


def _available_listings():
    now = timezone.now()
    today = timezone.localdate()
    queryset = SurplusListing.objects.filter(
        organization__kind=Organization.Kind.RESTAURANT,
        status=SurplusListing.Status.AVAILABLE,
        item__status=InventoryItem.Status.ACTIVE,
        item__quantity__gt=0,
    ).filter(
        Q(available_from__isnull=True) | Q(available_from__lte=now)
    ).filter(
        Q(available_until__isnull=True) | Q(available_until__gte=now)
    ).filter(
        Q(item__expiry_date__isnull=True) | Q(item__expiry_date__gte=today)
    ).select_related("organization", "item", "item__category")
    return _with_donor_quality(queryset).order_by("available_until", "item__expiry_date", "created_at")


@tenant_required
def restaurant_surplus(request):
    organization = request.user.organization
    listings = SurplusListing.objects.filter(organization=organization).select_related(
        "item", "item__category", "recipient_organization", "pickup_appointment"
    )
    published_feedback = DonationFeedback.objects.filter(
        donor_organization=organization,
        moderation_status=DonationFeedback.ModerationStatus.PUBLISHED,
    )
    feedback_summary = published_feedback.aggregate(
        average=Avg("overall_rating"), count=Count("pk"),
    )
    context = {
        "active_nav": "surplus",
        "listings": listings,
        "available_count": listings.filter(status=SurplusListing.Status.AVAILABLE).count(),
        "requested_count": listings.filter(status=SurplusListing.Status.REQUESTED).count(),
        "accepted_count": listings.filter(status=SurplusListing.Status.ACCEPTED).count(),
        "completed_count": listings.filter(status=SurplusListing.Status.COMPLETED).count(),
        "feedback_average": feedback_summary["average"],
        "feedback_count": feedback_summary["count"],
        "recent_feedback": published_feedback.select_related("listing__item", "recipient_organization")[:4],
    }
    return render(request, "inventory/surplus_management.html", context)


@tenant_required
def surplus_create(request):
    form = SurplusListingForm(request.POST or None, organization=request.user.organization)
    if request.method == "POST" and form.is_valid():
        quantity = form.cleaned_data["quantity"]
        selected_item_id = form.cleaned_data["item"].pk
        with transaction.atomic():
            item = get_object_or_404(
                InventoryItem.objects.select_for_update(),
                pk=selected_item_id,
                organization=request.user.organization,
                status=InventoryItem.Status.ACTIVE,
            )
            reserved = SurplusListing.objects.filter(
                item=item, status__in=ACTIVE_LISTING_STATUSES
            ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
            if item.expiry_date and item.expiry_date < timezone.localdate():
                form.add_error("item", "Expired items cannot be offered for donation.")
            elif reserved + quantity > item.quantity:
                form.add_error(
                    "quantity",
                    f"Only {max(Decimal('0'), item.quantity - reserved)} {item.unit} is unreserved. Existing active surplus listings are included.",
                )
            else:
                listing = form.save(commit=False)
                listing.organization = request.user.organization
                listing.item = item
                listing.created_by = request.user
                listing.status = SurplusListing.Status.AVAILABLE
                listing.save()
                # Notify only NGOs whose saved needs produce a reasonably strong match.
                ngo_workspaces = Organization.objects.filter(kind=Organization.Kind.NGO).prefetch_related("food_requirements")
                for ngo in ngo_workspaces:
                    match = score_listing_for_ngo(listing, ngo)
                    if match and match["score"] >= 60:
                        notify_organization(
                            ngo,
                            kind="matched_surplus",
                            title="A food offer matches your needs",
                            message=f"{item.name} is available from {request.user.organization.name}; match score {match['score']}%. Review the offer before requesting pickup.",
                            action_url="/ngo/",
                            listing=listing,
                        )
                messages.success(request, f"{item.name} is now visible to NGO and community-kitchen workspaces.")
                return redirect("surplus_management")
    return render(request, "inventory/surplus_form.html", {
        "active_nav": "surplus",
        "form": form,
        "page_title": "Offer surplus food",
        "submit_label": "Publish offer",
    })


@ngo_required
def ngo_dashboard(request):
    organization = request.user.organization
    available = _available_listings()
    my_requests = _with_donor_quality(SurplusListing.objects.filter(
        recipient_organization=organization,
        status__in=[SurplusListing.Status.REQUESTED, SurplusListing.Status.ACCEPTED],
    )).select_related("organization", "item", "item__category")
    my_completed = _with_donor_quality(SurplusListing.objects.filter(
        recipient_organization=organization,
        status=SurplusListing.Status.COMPLETED,
    )).select_related("organization", "item", "feedback").order_by("-completed_at")
    recommended_matches = rank_listings_for_ngo(available, organization, limit=8)
    upcoming_pickups = PickupAppointment.objects.filter(
        recipient_organization=organization,
        status__in=[PickupAppointment.Status.PROPOSED, PickupAppointment.Status.CONFIRMED],
        starts_at__gte=timezone.now(),
    ).select_related("listing__item", "donor_organization").order_by("starts_at")[:6]
    context = {
        "active_nav": "ngo",
        "available_listings": available,
        "recommended_matches": recommended_matches,
        "upcoming_pickups": upcoming_pickups,
        "my_requests": my_requests,
        "my_completed": my_completed[:12],
        "available_count": available.count(),
        "request_count": my_requests.count(),
        "completed_count": my_completed.count(),
        "feedback_pending_count": DonationFeedback.objects.filter(
            recipient_organization=organization,
            moderation_status=DonationFeedback.ModerationStatus.PENDING,
        ).count(),
    }
    return render(request, "inventory/ngo_dashboard.html", context)


@ngo_required
@require_POST
def ngo_request_surplus(request, pk):
    with transaction.atomic():
        listing = get_object_or_404(
            SurplusListing.objects.select_for_update(of=("self",)).select_related("organization", "item"),
            pk=pk,
        )
        now = timezone.now()
        if listing.status != SurplusListing.Status.AVAILABLE:
            messages.warning(request, "This offer is no longer available. Refresh the donation board.")
            return redirect("ngo_dashboard")
        if listing.available_from and listing.available_from > now:
            messages.warning(request, "This offer is not available for pickup yet.")
            return redirect("ngo_dashboard")
        if listing.available_until and listing.available_until < now:
            messages.warning(request, "The pickup window for this offer has ended.")
            return redirect("ngo_dashboard")
        if listing.item.expiry_date and listing.item.expiry_date < timezone.localdate():
            listing.status = SurplusListing.Status.CANCELLED
            listing.save(update_fields=["status", "updated_at"])
            messages.warning(request, "The item has expired and is no longer available.")
            return redirect("ngo_dashboard")
        item = get_object_or_404(
            InventoryItem.objects.select_for_update(),
            pk=listing.item_id,
            organization=listing.organization,
            status=InventoryItem.Status.ACTIVE,
        )
        reserved_elsewhere = SurplusListing.objects.filter(
            item=item, status__in=ACTIVE_LISTING_STATUSES
        ).exclude(pk=listing.pk).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
        if item.quantity - reserved_elsewhere < listing.quantity:
            listing.status = SurplusListing.Status.CANCELLED
            listing.save(update_fields=["status", "updated_at"])
            messages.warning(request, "The donor's available stock has changed, so this offer is no longer requestable.")
            return redirect("ngo_dashboard")
        if listing.organization.kind != Organization.Kind.RESTAURANT:
            messages.error(request, "Only restaurant workspaces can publish surplus offers.")
            return redirect("ngo_dashboard")
        listing.recipient_organization = request.user.organization
        listing.status = SurplusListing.Status.REQUESTED
        listing.requested_at = now
        listing.save(update_fields=["recipient_organization", "status", "requested_at", "updated_at"])
    notify_organization(
        listing.organization,
        kind="pickup_request",
        title="New NGO pickup request",
        message=f"{request.user.organization.name} requested {listing.quantity} {listing.item.unit} of {listing.item.name}.",
        action_url="/surplus/",
        listing=listing,
        exclude_user=request.user,
    )
    messages.success(request, "Pickup request sent to the donor. The restaurant must accept it before collection.")
    return redirect("ngo_dashboard")


@ngo_required
@require_POST
def ngo_withdraw_request(request, pk):
    listing = get_object_or_404(
        SurplusListing,
        pk=pk,
        recipient_organization=request.user.organization,
        status=SurplusListing.Status.REQUESTED,
    )
    listing.status = SurplusListing.Status.AVAILABLE
    listing.recipient_organization = None
    listing.requested_at = None
    listing.save(update_fields=["status", "recipient_organization", "requested_at", "updated_at"])
    notify_organization(
        listing.organization,
        kind="pickup_withdrawn",
        title="NGO pickup request withdrawn",
        message=f"The pickup request for {listing.item.name} has been withdrawn. The offer is available again.",
        action_url="/surplus/",
        listing=listing,
        exclude_user=request.user,
    )
    messages.success(request, "Pickup request withdrawn. The food offer is available again.")
    return redirect("ngo_dashboard")


@tenant_required
@require_POST
def surplus_accept(request, pk):
    with transaction.atomic():
        listing = get_object_or_404(
            SurplusListing.objects.select_for_update(of=("self",)).select_related("recipient_organization", "item"),
            pk=pk,
            organization=request.user.organization,
            status=SurplusListing.Status.REQUESTED,
        )
        if not listing.recipient_organization or listing.recipient_organization.kind != Organization.Kind.NGO:
            messages.error(request, "This offer has no valid NGO pickup request.")
            return redirect("surplus_management")
        listing.status = SurplusListing.Status.ACCEPTED
        listing.accepted_at = timezone.now()
        listing.save(update_fields=["status", "accepted_at", "updated_at"])
    notify_organization(
        listing.recipient_organization,
        kind="pickup_accepted",
        title="Restaurant accepted your request",
        message=f"{listing.organization.name} accepted your request for {listing.item.name}. Propose a pickup time in the pickup calendar.",
        action_url="/pickups/",
        listing=listing,
        exclude_user=request.user,
    )
    messages.success(request, f"Pickup request from {listing.recipient_organization.name} accepted.")
    return redirect("surplus_management")


@tenant_required
@require_POST
def surplus_complete(request, pk):
    with transaction.atomic():
        listing = get_object_or_404(
            SurplusListing.objects.select_for_update(of=("self",)).select_related("item", "recipient_organization"),
            pk=pk,
            organization=request.user.organization,
            status=SurplusListing.Status.ACCEPTED,
        )
        item = get_object_or_404(
            InventoryItem.objects.select_for_update(),
            pk=listing.item_id,
            organization=request.user.organization,
        )
        remaining_reserved = SurplusListing.objects.filter(
            item=item,
            status__in=ACTIVE_LISTING_STATUSES,
        ).exclude(pk=listing.pk).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
        if item.expiry_date and item.expiry_date < timezone.localdate():
            messages.error(request, "This item has expired. Do not complete the handoff; cancel the listing and review the stock.")
            return redirect("surplus_management")
        appointment = getattr(listing, "pickup_appointment", None)
        if appointment and appointment.status != PickupAppointment.Status.CONFIRMED:
            messages.error(request, "The pickup appointment must be confirmed by both organisations before the handoff can be completed. Reschedule or confirm the slot first.")
            return redirect("surplus_management")
        if item.quantity < listing.quantity:
            messages.error(request, "There is not enough current stock to complete this donation. Update stock or cancel the offer.")
            return redirect("surplus_management")
        if item.quantity - listing.quantity < remaining_reserved:
            messages.error(request, "Other active surplus offers reserve part of this stock. Resolve those offers before completing this donation.")
            return redirect("surplus_management")
        before = item.quantity
        item.quantity = before - listing.quantity
        item.status = InventoryItem.Status.ACTIVE if item.quantity > 0 else InventoryItem.Status.DEPLETED
        item.save(update_fields=["quantity", "status", "updated_at"])
        create_transaction(
            item=item,
            organization=request.user.organization,
            actor=request.user,
            kind=InventoryTransaction.Kind.DONATED,
            delta=-listing.quantity,
            after=item.quantity,
            note=f"Surplus donation completed via listing #{listing.pk}",
        )
        SurplusDonationLog.objects.create(
            organization=request.user.organization,
            item=item,
            quantity=listing.quantity,
            status=SurplusDonationLog.Status.DONATED,
            note=f"Completed surplus listing #{listing.pk}; recipient: {listing.recipient_organization.name if listing.recipient_organization else 'not recorded'}",
            recorded_by=request.user,
        )
        listing.status = SurplusListing.Status.COMPLETED
        listing.completed_at = timezone.now()
        listing.save(update_fields=["status", "completed_at", "updated_at"])
        if appointment and appointment.status == PickupAppointment.Status.CONFIRMED:
            appointment.status = PickupAppointment.Status.COMPLETED
            appointment.save(update_fields=["status", "updated_at"])
            PickupScheduleEvent.objects.create(
                appointment=appointment,
                actor=request.user,
                action="completed",
                starts_at=appointment.starts_at,
                ends_at=appointment.ends_at,
                note="Donation handoff recorded as completed",
            )
    completion_message = f"{listing.quantity} {item.unit} of {item.name} was marked as donated. The donor's stock has been updated."
    for target in (listing.organization, listing.recipient_organization):
        notify_organization(
            target,
            kind="donation_completed",
            title="Food handoff recorded",
            message=completion_message,
            action_url="/impact/",
            listing=listing,
            appointment=appointment,
        )
    messages.success(request, f"Donation completed. {listing.quantity} {item.unit} of {item.name} has been deducted from stock and recorded in history.")
    return redirect("surplus_management")


@tenant_required
@require_POST
def surplus_cancel(request, pk):
    listing = get_object_or_404(
        SurplusListing,
        pk=pk,
        organization=request.user.organization,
        status__in=ACTIVE_LISTING_STATUSES,
    )
    listing.status = SurplusListing.Status.CANCELLED
    listing.save(update_fields=["status", "updated_at"])
    appointment = getattr(listing, "pickup_appointment", None)
    if appointment and appointment.status not in {PickupAppointment.Status.COMPLETED, PickupAppointment.Status.CANCELLED}:
        appointment.status = PickupAppointment.Status.CANCELLED
        appointment.save(update_fields=["status", "updated_at"])
        PickupScheduleEvent.objects.create(
            appointment=appointment, actor=request.user, action="cancelled",
            starts_at=appointment.starts_at, ends_at=appointment.ends_at,
            note="Surplus listing cancelled by donor",
        )
        if listing.recipient_organization_id:
            notify_organization(listing.recipient_organization, kind="donation_cancelled", title="Surplus offer cancelled", message=f"The offer for {listing.item.name} was cancelled by the donor.", action_url="/ngo/", listing=listing, appointment=appointment, exclude_user=request.user)
    messages.success(request, "Surplus offer cancelled.")
    return redirect("surplus_management")


@tenant_required
def restaurant_feedback(request):
    """Show moderated, completed-donation feedback received by this restaurant."""
    organization = request.user.organization
    feedback = DonationFeedback.objects.filter(
        donor_organization=organization,
        moderation_status=DonationFeedback.ModerationStatus.PUBLISHED,
    ).select_related("listing__item", "recipient_organization").order_by("-created_at")
    summary = feedback.aggregate(
        average=Avg("overall_rating"),
        food_condition=Avg("food_condition_rating"),
        taste=Avg("taste_rating"),
        packaging=Avg("packaging_rating"),
        pickup=Avg("pickup_experience_rating"),
        count=Count("pk"),
    )
    return render(request, "inventory/restaurant_feedback.html", {
        "active_nav": "feedback",
        "feedback": feedback,
        "summary": summary,
    })


@ngo_required
def donation_feedback_create(request, pk):
    """Allow an NGO to review a donation only after a completed handoff."""
    organization = request.user.organization
    listing = get_object_or_404(
        SurplusListing.objects.select_related("organization", "item"),
        pk=pk,
        recipient_organization=organization,
        status=SurplusListing.Status.COMPLETED,
    )
    existing = DonationFeedback.objects.filter(listing=listing).first()
    if existing:
        messages.info(request, f"Feedback for this donation has already been submitted ({existing.get_moderation_status_display().lower()}).")
        return redirect("ngo_dashboard")

    form = DonationFeedbackForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            locked_listing = get_object_or_404(
                SurplusListing.objects.select_for_update(of=("self",)),
                pk=listing.pk,
                recipient_organization=organization,
                status=SurplusListing.Status.COMPLETED,
            )
            if DonationFeedback.objects.filter(listing=locked_listing).exists():
                messages.warning(request, "Feedback has already been submitted for this donation.")
                return redirect("ngo_dashboard")
            review = form.save(commit=False)
            review.listing = locked_listing
            review.donor_organization = locked_listing.organization
            review.recipient_organization = organization
            review.submitted_by = request.user
            review.moderation_status = DonationFeedback.ModerationStatus.PENDING
            review.full_clean()
            review.save()
        messages.success(request, "Thank you. Your donation feedback has been submitted for administrator review.")
        return redirect("ngo_dashboard")

    return render(request, "inventory/donation_feedback_form.html", {
        "active_nav": "ngo",
        "listing": listing,
        "form": form,
    })


@tenant_required
def purchase_commitments(request):
    """Record and review expected deliveries; pending quantities feed reorder logic."""
    organization = request.user.organization
    form = PurchaseCommitmentForm(request.POST or None, organization=organization)
    if request.method == "POST" and form.is_valid():
        commitment = form.save(commit=False)
        commitment.organization = organization
        commitment.created_by = request.user
        try:
            commitment.full_clean()
            commitment.save()
        except Exception as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Incoming stock commitment saved. Eligible deliveries will be considered by future reorder recommendations.")
            return redirect("purchase_commitments")

    commitments = PurchaseCommitment.objects.filter(
        organization=organization,
    ).select_related("item", "created_by", "received_by")
    pending = commitments.filter(status=PurchaseCommitment.Status.PENDING)
    today = timezone.localdate()
    upcoming_count = pending.filter(expected_delivery_date__gte=today).count()
    overdue_count = pending.filter(expected_delivery_date__lt=today).count()
    return render(request, "inventory/purchase_commitments.html", {
        "active_nav": "purchases",
        "form": form,
        "commitments": commitments[:40],
        "pending_count": pending.count(),
        "upcoming_count": upcoming_count,
        "overdue_count": overdue_count,
        "today": today,
    })


@tenant_required
@require_POST
def purchase_commitment_receive(request, pk):
    organization = request.user.organization
    with transaction.atomic():
        commitment = get_object_or_404(
            PurchaseCommitment.objects.select_for_update(of=("self",)),
            pk=pk,
            organization=organization,
            status=PurchaseCommitment.Status.PENDING,
        )
        item = get_object_or_404(
            InventoryItem.objects.select_for_update(),
            pk=commitment.item_id,
            organization=organization,
        )
        if item.expiry_date and item.expiry_date < timezone.localdate():
            messages.error(
                request,
                "This inventory lot has expired. Do not add a new batch to it; create a separate inventory item with the new batch expiry date.",
            )
            return redirect("purchase_commitments")
        if item.storage_capacity is not None and item.quantity + commitment.quantity > item.storage_capacity:
            messages.error(
                request,
                f"Receiving this delivery would exceed the configured storage capacity by {item.quantity + commitment.quantity - item.storage_capacity} {item.unit}. Adjust capacity or stock before confirming receipt.",
            )
            return redirect("purchase_commitments")
        before = item.quantity
        item.quantity = before + commitment.quantity
        if item.quantity > 0:
            item.status = InventoryItem.Status.ACTIVE
        item.save(update_fields=["quantity", "status", "updated_at"])
        create_transaction(
            item=item,
            organization=organization,
            actor=request.user,
            kind=InventoryTransaction.Kind.RECEIVED,
            delta=commitment.quantity,
            after=item.quantity,
            note=f"Purchase commitment #{commitment.pk} received ({commitment.reference or 'no reference'})",
        )
        HistoricalRecord.objects.create(
            organization=organization,
            item=item,
            record_type=HistoricalRecord.RecordType.PURCHASE,
            record_date=timezone.localdate(),
            quantity=commitment.quantity,
            unit=item.unit,
            reference=f"PURCHASE-COMMITMENT-{commitment.pk}",
            source=HistoricalRecord.Source.MANUAL,
            notes=f"Received purchase commitment #{commitment.pk} ({commitment.reference or 'no supplier reference'})",
            created_by=request.user,
        )
        commitment.status = PurchaseCommitment.Status.RECEIVED
        commitment.received_by = request.user
        commitment.received_at = timezone.now()
        commitment.save(update_fields=["status", "received_by", "received_at", "updated_at"])
    messages.success(request, f"Received {commitment.quantity} {item.unit} of {item.name}. On-hand inventory has been updated.")
    return redirect("purchase_commitments")


@tenant_required
@require_POST
def purchase_commitment_cancel(request, pk):
    with transaction.atomic():
        commitment = get_object_or_404(
            PurchaseCommitment.objects.select_for_update(of=("self",)),
            pk=pk,
            organization=request.user.organization,
            status=PurchaseCommitment.Status.PENDING,
        )
        commitment.status = PurchaseCommitment.Status.CANCELLED
        commitment.save(update_fields=["status", "updated_at"])
    messages.success(request, "Incoming stock commitment cancelled. It will no longer reduce reorder suggestions.")
    return redirect("purchase_commitments")
