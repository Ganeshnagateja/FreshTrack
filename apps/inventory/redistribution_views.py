import calendar
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.decorators import ngo_required, tenant_required
from apps.accounts.forms import OrganizationProfileForm
from apps.accounts.models import Organization
from .forms import NGOFoodRequirementForm, PickupAppointmentForm
from .models import (
    NGOFoodRequirement,
    PickupAppointment,
    PickupScheduleEvent,
    PlatformNotification,
    SurplusListing,
)
from .notifications import notify_organization


def _organizations_for_user(user):
    organization = getattr(user, "organization", None)
    return organization, organization.kind if organization else None


@login_required
def restaurant_workspace_profile(request):
    organization = getattr(request.user, "organization", None)
    if not organization or organization.kind != Organization.Kind.RESTAURANT:
        return HttpResponseForbidden("Restaurant workspace required.")
    form = OrganizationProfileForm(request.POST or None, instance=organization)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Restaurant pickup location saved. Exact listing coordinates can override this workspace location.")
        return redirect("restaurant_workspace_profile")
    return render(request, "inventory/workspace_profile.html", {
        "active_nav": "profile",
        "form": form,
    })


@ngo_required
def ngo_requirements(request):
    organization = request.user.organization
    profile_form = OrganizationProfileForm(request.POST if request.method == "POST" and request.POST.get("form_action") == "profile" else None, instance=organization, prefix="profile")
    requirement_form = NGOFoodRequirementForm(request.POST if request.method == "POST" and request.POST.get("form_action") == "requirement" else None, organization=organization)

    if request.method == "POST" and request.POST.get("form_action") == "profile" and profile_form.is_valid():
        profile_form.save()
        messages.success(request, "Workspace pickup location saved. Coordinates improve proximity recommendations.")
        return redirect("ngo_requirements")

    if request.method == "POST" and request.POST.get("form_action") == "requirement" and requirement_form.is_valid():
        requirement = requirement_form.save(commit=False)
        requirement.organization = organization
        requirement.full_clean()
        requirement.save()
        messages.success(request, "Food requirement saved. New recommendations will use this need profile.")
        return redirect("ngo_requirements")

    requirements = NGOFoodRequirement.objects.filter(organization=organization).select_related("category")
    return render(request, "inventory/ngo_requirements.html", {
        "active_nav": "needs",
        "profile_form": profile_form,
        "requirement_form": requirement_form,
        "requirements": requirements,
    })


@ngo_required
def ngo_requirement_update(request, pk):
    organization = request.user.organization
    requirement = get_object_or_404(NGOFoodRequirement, pk=pk, organization=organization)
    form = NGOFoodRequirementForm(request.POST or None, instance=requirement, organization=organization)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        updated.organization = organization
        updated.full_clean()
        updated.save()
        messages.success(request, "Food requirement updated. Matching recommendations will use the new values.")
        return redirect("ngo_requirements")
    return render(request, "inventory/ngo_requirement_update.html", {
        "active_nav": "needs",
        "requirement": requirement,
        "form": form,
    })


@ngo_required
@require_POST
def ngo_requirement_toggle(request, pk):
    requirement = get_object_or_404(NGOFoodRequirement, pk=pk, organization=request.user.organization)
    requirement.is_active = not requirement.is_active
    requirement.save(update_fields=["is_active", "updated_at"])
    messages.success(request, "Food requirement updated.")
    return redirect("ngo_requirements")


@login_required
def pickup_calendar(request):
    organization, kind = _organizations_for_user(request.user)
    if not organization or kind not in {Organization.Kind.RESTAURANT, Organization.Kind.NGO}:
        return HttpResponseForbidden("A restaurant or NGO workspace is required.")

    today = timezone.localdate()
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
        if month < 1 or month > 12 or year < today.year - 2 or year > today.year + 2:
            raise ValueError
    except (TypeError, ValueError):
        year, month = today.year, today.month

    scoped_appointments = PickupAppointment.objects.filter(
        Q(donor_organization=organization) | Q(recipient_organization=organization)
    ).select_related("listing__item", "donor_organization", "recipient_organization", "proposed_by")
    appointments = scoped_appointments.filter(
        status__in=[PickupAppointment.Status.PROPOSED, PickupAppointment.Status.CONFIRMED]
    ).order_by("starts_at")
    history = scoped_appointments.filter(
        status__in=[PickupAppointment.Status.COMPLETED, PickupAppointment.Status.CANCELLED]
    ).order_by("-updated_at")[:12]

    by_day = {}
    for appointment in appointments:
        local_day = timezone.localtime(appointment.starts_at).date()
        if local_day.year == year and local_day.month == month:
            by_day.setdefault(local_day, []).append(appointment)

    weeks = []
    for week in calendar.monthcalendar(year, month):
        cells = []
        for day_number in week:
            day = date(year, month, day_number) if day_number else None
            cells.append({"date": day, "appointments": by_day.get(day, []) if day else [], "is_today": day == today if day else False})
        weeks.append(cells)

    previous = (date(year, month, 1) - timedelta(days=1))
    next_month = date(year + (1 if month == 12 else 0), 1 if month == 12 else month + 1, 1)
    return render(request, "inventory/pickup_calendar.html", {
        "active_nav": "pickups",
        "month_label": date(year, month, 1).strftime("%B %Y"),
        "weeks": weeks,
        "previous_month": previous.month,
        "previous_year": previous.year,
        "next_month": next_month.month,
        "next_year": next_month.year,
        "upcoming": appointments.filter(starts_at__gte=timezone.now())[:20],
        "history": history,
        "today": today,
    })


@login_required
def pickup_schedule(request, listing_id):
    listing = get_object_or_404(SurplusListing.objects.select_related("organization", "recipient_organization", "item"), pk=listing_id)
    organization = getattr(request.user, "organization", None)
    if not organization or organization.pk not in {listing.organization_id, listing.recipient_organization_id}:
        return HttpResponseForbidden("Only the donor and requesting NGO can coordinate this pickup.")
    if listing.status != SurplusListing.Status.ACCEPTED:
        messages.warning(request, "The restaurant must accept the donation request before a pickup can be scheduled.")
        return redirect("pickup_calendar")

    appointment = getattr(listing, "pickup_appointment", None)
    form = PickupAppointmentForm(request.POST or None, existing_appointment=appointment)
    if request.method == "POST" and form.is_valid():
        starts_at = form.cleaned_data["starts_at"]
        ends_at = form.cleaned_data["ends_at"]
        if listing.available_from and starts_at < listing.available_from:
            form.add_error("starts_at", "Pickup cannot start before the listing's availability window.")
        if listing.available_until and ends_at > listing.available_until:
            form.add_error("ends_at", "Pickup must finish before the listing's availability window closes.")
        if listing.item.expiry_date and timezone.localtime(ends_at).date() > listing.item.expiry_date:
            form.add_error("ends_at", "Pickup must finish on or before the item's expiry date.")
        organization_ids = [listing.organization_id, listing.recipient_organization_id]
        conflicts = PickupAppointment.objects.filter(
            status__in=[PickupAppointment.Status.PROPOSED, PickupAppointment.Status.CONFIRMED],
            starts_at__lt=ends_at,
            ends_at__gt=starts_at,
        ).filter(
            Q(donor_organization_id__in=organization_ids) | Q(recipient_organization_id__in=organization_ids)
        ).exclude(listing_id=listing.pk)
        if conflicts.exists():
            form.add_error(None, "The donor or recipient already has another pickup during this time. Choose a different slot.")
        if not form.errors:
            with transaction.atomic():
                appointment, created = PickupAppointment.objects.select_for_update().get_or_create(
                    listing=listing,
                    defaults={
                        "donor_organization": listing.organization,
                        "recipient_organization": listing.recipient_organization,
                        "starts_at": form.cleaned_data["starts_at"],
                        "ends_at": form.cleaned_data["ends_at"],
                        "status": PickupAppointment.Status.PROPOSED,
                        "proposed_by": request.user,
                        "note": form.cleaned_data.get("note", ""),
                    },
                )
                if not created:
                    appointment.donor_organization = listing.organization
                    appointment.recipient_organization = listing.recipient_organization
                    appointment.starts_at = form.cleaned_data["starts_at"]
                    appointment.ends_at = form.cleaned_data["ends_at"]
                    appointment.status = PickupAppointment.Status.PROPOSED
                    appointment.proposed_by = request.user
                    appointment.confirmed_by = None
                    appointment.confirmed_at = None
                    appointment.note = form.cleaned_data.get("note", "")
                    appointment.save()
                action = "proposed" if created else "rescheduled"
                PickupScheduleEvent.objects.create(
                    appointment=appointment,
                    actor=request.user,
                    action=action,
                    starts_at=appointment.starts_at,
                    ends_at=appointment.ends_at,
                    note=appointment.note,
                )
            counterpart = listing.recipient_organization if organization.pk == listing.organization_id else listing.organization
            notify_organization(
                counterpart,
                kind="pickup_proposed",
                title="Pickup time needs confirmation",
                message=f"{request.user.organization.name} proposed {timezone.localtime(appointment.starts_at):%d %b %Y, %I:%M %p} for {listing.item.name}.",
                action_url="/pickups/",
                listing=listing,
                appointment=appointment,
                exclude_user=request.user,
            )
            messages.success(request, "Pickup slot sent to the other organisation for confirmation.")
            return redirect("pickup_calendar")

    return render(request, "inventory/pickup_schedule_form.html", {
        "active_nav": "pickups",
        "listing": listing,
        "appointment": appointment,
        "form": form,
        "is_donor": organization.pk == listing.organization_id,
    })


@login_required
@require_POST
def pickup_confirm(request, pk):
    with transaction.atomic():
        appointment = get_object_or_404(
            PickupAppointment.objects.select_for_update(of=("self",)).select_related("listing__item", "donor_organization", "recipient_organization", "proposed_by"),
            pk=pk,
        )
        organization = getattr(request.user, "organization", None)
        if not organization or organization.pk not in {appointment.donor_organization_id, appointment.recipient_organization_id}:
            return HttpResponseForbidden("Only the donor or recipient can confirm this pickup.")
        if appointment.status != PickupAppointment.Status.PROPOSED:
            messages.info(request, "This pickup slot is no longer awaiting confirmation.")
            return redirect("pickup_calendar")
        if appointment.proposed_by and appointment.proposed_by.organization_id == organization.pk:
            messages.error(request, "The organisation that proposed this slot cannot confirm it on behalf of the other organisation.")
            return redirect("pickup_calendar")
        appointment.status = PickupAppointment.Status.CONFIRMED
        appointment.confirmed_by = request.user
        appointment.confirmed_at = timezone.now()
        appointment.save(update_fields=["status", "confirmed_by", "confirmed_at", "updated_at"])
        PickupScheduleEvent.objects.create(
            appointment=appointment,
            actor=request.user,
            action="confirmed",
            starts_at=appointment.starts_at,
            ends_at=appointment.ends_at,
            note=appointment.note,
        )
    for target in (appointment.donor_organization, appointment.recipient_organization):
        notify_organization(
            target,
            kind="pickup_confirmed",
            title="Pickup slot confirmed",
            message=f"Pickup for {appointment.listing.item.name} is confirmed for {timezone.localtime(appointment.starts_at):%d %b %Y, %I:%M %p}.",
            action_url="/pickups/",
            listing=appointment.listing,
            appointment=appointment,
        )
    messages.success(request, "Pickup confirmed. Both workspaces have been notified.")
    return redirect("pickup_calendar")


@login_required
@require_POST
def pickup_cancel(request, pk):
    with transaction.atomic():
        appointment = get_object_or_404(PickupAppointment.objects.select_for_update().select_related("listing__item", "donor_organization", "recipient_organization"), pk=pk)
        organization = getattr(request.user, "organization", None)
        if not organization or organization.pk not in {appointment.donor_organization_id, appointment.recipient_organization_id}:
            return HttpResponseForbidden("Only the donor or recipient can cancel this pickup.")
        if appointment.status == PickupAppointment.Status.COMPLETED:
            messages.error(request, "A completed pickup cannot be cancelled.")
            return redirect("pickup_calendar")
        appointment.status = PickupAppointment.Status.CANCELLED
        appointment.save(update_fields=["status", "updated_at"])
        PickupScheduleEvent.objects.create(appointment=appointment, actor=request.user, action="cancelled", starts_at=appointment.starts_at, ends_at=appointment.ends_at, note="Pickup slot cancelled")
    counterpart = appointment.recipient_organization if organization.pk == appointment.donor_organization_id else appointment.donor_organization
    notify_organization(counterpart, kind="pickup_cancelled", title="Pickup slot cancelled", message=f"The pickup for {appointment.listing.item.name} has been cancelled.", action_url="/pickups/", listing=appointment.listing, appointment=appointment, exclude_user=request.user)
    messages.success(request, "Pickup slot cancelled and the other organisation notified.")
    return redirect("pickup_calendar")


@login_required
def notification_center(request):
    notifications = PlatformNotification.objects.filter(user=request.user).select_related("listing", "appointment")[:100]
    unread_count = PlatformNotification.objects.filter(user=request.user, read_at__isnull=True).count()
    return render(request, "inventory/notifications.html", {"active_nav": "notifications", "notifications": notifications, "unread_count": unread_count})


@login_required
@require_POST
def notification_mark_read(request, pk):
    notification = get_object_or_404(PlatformNotification, pk=pk, user=request.user)
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at"])
    target = notification.action_url or "/notifications/"
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        target = "/notifications/"
    return redirect(target)


@login_required
@require_POST
def notification_mark_all_read(request):
    PlatformNotification.objects.filter(user=request.user, read_at__isnull=True).update(read_at=timezone.now())
    messages.success(request, "All notifications marked as read.")
    return redirect("notification_center")


@login_required
def impact_dashboard(request):
    organization = getattr(request.user, "organization", None)
    if not organization and not request.user.is_superuser:
        return HttpResponseForbidden("A registered workspace is required to view impact analytics.")
    return render(request, "inventory/impact_dashboard.html", {"active_nav": "impact"})
