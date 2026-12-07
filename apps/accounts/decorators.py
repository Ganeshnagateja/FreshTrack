from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .models import Organization


def tenant_required(view_func):
    """Protect restaurant/food-business inventory features and workspace data."""
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if request.user.is_superuser:
            return redirect("admin_console")
        if request.user.is_staff:
            return redirect("admin:index")
        if not request.user.organization_id:
            messages.warning(request, "Set up a workspace before opening this page.")
            return redirect("organization_setup")
        if request.user.organization.kind != Organization.Kind.RESTAURANT:
            messages.info(request, "That workspace uses the NGO portal. Open your NGO dashboard instead.")
            return redirect("ngo_dashboard")
        return view_func(request, *args, **kwargs)
    return wrapped


def ngo_required(view_func):
    """Protect NGO-only donation discovery and pickup-request features."""
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if request.user.is_superuser:
            return redirect("admin_console")
        if request.user.is_staff:
            return redirect("admin:index")
        if not request.user.organization_id:
            messages.warning(request, "Set up a workspace before opening this page.")
            return redirect("organization_setup")
        if request.user.organization.kind != Organization.Kind.NGO:
            messages.info(request, "This area is for NGO and community-kitchen workspaces.")
            return redirect("dashboard")
        return view_func(request, *args, **kwargs)
    return wrapped
