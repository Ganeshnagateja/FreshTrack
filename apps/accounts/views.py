from uuid import uuid4

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from apps.inventory.models import (
    HistoricalRecord, InventoryItem, InventoryTransaction, OrganizationAPIKey,
    SurplusDonationLog, SurplusListing, ExpiryAlert, ForecastRun,
    DemandForecast, WasteRiskAssessment, ReorderRecommendation, DonationFeedback,
)
from .forms import RegisterForm
from .models import Organization, User


def home_for_user(user):
    if user.is_superuser:
        return "admin_console"
    if user.is_staff:
        return "admin:index"
    if user.organization_id and user.organization.kind == Organization.Kind.NGO:
        return "ngo_dashboard"
    return "dashboard"


def landing_page(request):
    if request.user.is_authenticated:
        return redirect(home_for_user(request.user))
    return render(request, "landing.html")


def login_choice(request):
    if request.user.is_authenticated:
        return redirect(home_for_user(request.user))
    return render(request, "accounts/login_choice.html")


def register(request, kind=None):
    if request.user.is_authenticated:
        return redirect(home_for_user(request.user))
    if kind is None:
        return render(request, "accounts/choose_registration.html")
    if kind not in {Organization.Kind.RESTAURANT, Organization.Kind.NGO}:
        return redirect("landing")

    form = RegisterForm(request.POST or None, organization_kind=kind)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, f"Your {user.organization.name} workspace is ready.")
        return redirect(home_for_user(user))
    return render(request, "accounts/register.html", {
        "form": form,
        "organization_kind": kind,
        "organization_label": "NGO / community kitchen" if kind == Organization.Kind.NGO else "restaurant or food business",
        "login_route": "ngo_login" if kind == Organization.Kind.NGO else "restaurant_login",
    })


class RoleLoginView(LoginView):
    template_name = "registration/role_login.html"
    organization_kind = Organization.Kind.RESTAURANT
    portal_label = "Restaurant / food business"
    register_kind = Organization.Kind.RESTAURANT

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(home_for_user(request.user))
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            "portal_label": self.portal_label,
            "organization_kind": self.organization_kind,
            "registration_url": reverse("register_kind", kwargs={"kind": self.register_kind}),
            "other_login_url": reverse("ngo_login") if self.organization_kind == Organization.Kind.RESTAURANT else reverse("restaurant_login"),
            "other_login_label": "NGO / community kitchen" if self.organization_kind == Organization.Kind.RESTAURANT else "Restaurant / food business",
        })
        return context

    def form_valid(self, form):
        user = form.get_user()
        if user.is_staff or user.is_superuser:
            form.add_error(None, "Administrator accounts must use the Admin sign-in at the top of the landing page.")
            return self.form_invalid(form)
        if not user.organization_id or user.organization.kind != self.organization_kind:
            form.add_error(None, f"This account is not registered for the {self.portal_label} portal. Choose the correct sign-in type.")
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return self.get_redirect_url() or reverse("ngo_dashboard" if self.organization_kind == Organization.Kind.NGO else "dashboard")


class RestaurantLoginView(RoleLoginView):
    organization_kind = Organization.Kind.RESTAURANT
    portal_label = "Restaurant / food business"
    register_kind = Organization.Kind.RESTAURANT


class NGOLoginView(RoleLoginView):
    organization_kind = Organization.Kind.NGO
    portal_label = "NGO / community kitchen"
    register_kind = Organization.Kind.NGO


@login_required
def organization_setup(request):
    if request.user.organization_id:
        return redirect(home_for_user(request.user))
    if request.method == "POST":
        name = request.POST.get("organization_name", "").strip()
        kind = request.POST.get("organization_kind", Organization.Kind.RESTAURANT)
        if kind not in {Organization.Kind.RESTAURANT, Organization.Kind.NGO}:
            kind = Organization.Kind.RESTAURANT
        if name:
            slug = f"{slugify(name)[:130] or 'workspace'}-{uuid4().hex[:6]}"
            with transaction.atomic():
                org = Organization.objects.create(name=name, slug=slug, kind=kind)
                request.user.organization = org
                request.user.save(update_fields=["organization"])
            messages.success(request, "Workspace created successfully.")
            return redirect(home_for_user(request.user))
        messages.error(request, "Enter a business or organization name.")
    return render(request, "accounts/organization_setup.html")


def superuser_required(view_func):
    """Only active Django superusers may access cross-tenant administration."""
    from functools import wraps
    from django.contrib.auth.views import redirect_to_login
    
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("admin:login"))
        if not request.user.is_active or not request.user.is_superuser:
            return HttpResponseForbidden("Platform administration requires a superuser account.")
        return view_func(request, *args, **kwargs)
    return wrapped


@superuser_required
def admin_console(request):
    organizations = Organization.objects.annotate(
        users_count=Count("users", distinct=True),
        items_count=Count("inventory_items", distinct=True),
        history_count=Count("historical_records", distinct=True),
        listing_count=Count("surplus_listings", distinct=True),
    )
    pending_feedback = DonationFeedback.objects.filter(
        moderation_status=DonationFeedback.ModerationStatus.PENDING,
    ).select_related("listing__item", "donor_organization", "recipient_organization", "submitted_by")[:30]
    context = {
        "organizations": organizations,
        "organization_count": Organization.objects.count(),
        "user_count": User.objects.count(),
        "inventory_count": InventoryItem.objects.count(),
        "listing_count": SurplusListing.objects.count(),
        "pending_feedback": pending_feedback,
        "pending_feedback_count": DonationFeedback.objects.filter(
            moderation_status=DonationFeedback.ModerationStatus.PENDING,
        ).count(),
    }
    return render(request, "accounts/admin_console.html", context)


@superuser_required
@require_POST
def moderate_donation_feedback(request, pk):
    feedback = get_object_or_404(DonationFeedback, pk=pk)
    action = request.POST.get("action", "").strip().lower()
    if action not in {"publish", "hide"}:
        messages.error(request, "Choose publish or hide to moderate this review.")
        return redirect("admin_console")
    feedback.moderation_status = (
        DonationFeedback.ModerationStatus.PUBLISHED
        if action == "publish" else DonationFeedback.ModerationStatus.HIDDEN
    )
    feedback.moderation_note = request.POST.get("moderation_note", "").strip()[:240]
    feedback.moderated_by = request.user
    feedback.moderated_at = timezone.now()
    feedback.save(update_fields=["moderation_status", "moderation_note", "moderated_by", "moderated_at", "updated_at"])
    label = "published" if action == "publish" else "hidden"
    messages.success(request, f"Donation feedback #{feedback.pk} was {label}.")
    return redirect("admin_console")


def purge_organization(organization):
    """Permanently remove a workspace and the records that protect its inventory.

    Shared by the HTML admin console and the Flutter JSON API so both paths
    apply the same deletion order.
    """
    if organization.users.filter(is_superuser=True).exists():
        raise ValueError("This workspace is linked to a superuser account and cannot be removed.")

    # Delete dependent records explicitly before inventory, because transaction,
    # history and donation audit models intentionally protect their inventory item.
    with transaction.atomic():
        # If the removed workspace was an NGO recipient, release its pending/accepted
        # requests back to the public pool instead of leaving orphaned reservations.
        SurplusListing.objects.filter(
            recipient_organization=organization,
            status__in=[SurplusListing.Status.REQUESTED, SurplusListing.Status.ACCEPTED],
        ).update(
            recipient_organization=None,
            status=SurplusListing.Status.AVAILABLE,
            requested_at=None,
            accepted_at=None,
        )
        HistoricalRecord.objects.filter(organization=organization).delete()
        InventoryTransaction.objects.filter(organization=organization).delete()
        ExpiryAlert.objects.filter(organization=organization).delete()
        SurplusDonationLog.objects.filter(organization=organization).delete()
        SurplusListing.objects.filter(organization=organization).delete()
        OrganizationAPIKey.objects.filter(organization=organization).delete()
        ForecastRun.objects.filter(organization=organization).delete()
        # Most prediction child records cascade with ForecastRun, but item-scoped
        # relationships also need deleting before the organization's inventory.
        organization_items = InventoryItem.objects.filter(organization=organization)
        DemandForecast.objects.filter(item__in=organization_items).delete()
        WasteRiskAssessment.objects.filter(item__in=organization_items).delete()
        ReorderRecommendation.objects.filter(item__in=organization_items).delete()
        organization_items.delete()
        User.objects.filter(organization=organization).delete()
        organization.delete()


@superuser_required
@require_POST
def delete_organization(request, pk):
    organization = get_object_or_404(Organization, pk=pk)
    confirmation = request.POST.get("confirm_name", "").strip()
    if confirmation != organization.name:
        messages.error(request, "The organization name did not match. Nothing was deleted.")
        return redirect("admin_console")
    try:
        purge_organization(organization)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("admin_console")
    messages.success(request, f"Workspace '{organization.name}' and its associated data were permanently deleted.")
    return redirect("admin_console")
