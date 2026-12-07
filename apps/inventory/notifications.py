"""Workspace notifications for donation and pickup coordination."""

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import PlatformNotification


def notify_organization(organization, *, kind, title, message, action_url="", listing=None, appointment=None, exclude_user=None):
    """Create per-user in-app notifications and send optional email notices."""
    if organization is None:
        return 0
    recipients = organization.users.filter(is_active=True).exclude(pk=getattr(exclude_user, "pk", None))
    created = 0
    for user in recipients:
        PlatformNotification.objects.create(
            user=user,
            organization=organization,
            listing=listing,
            appointment=appointment,
            kind=kind,
            title=title,
            message=message,
            action_url=action_url,
        )
        created += 1
        if user.email:
            try:
                send_mail(
                    subject=f"FreshTrack: {title}",
                    message=f"{message}\n\nOpen FreshTrack: {action_url or '/'}",
                    from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
                    recipient_list=[user.email],
                    fail_silently=True,
                )
            except Exception:
                # In-app notification persistence is the primary delivery guarantee.
                pass
    return created
