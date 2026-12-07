from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from .models import OrganizationAPIKey


class OrganizationAPIKeyAuthentication(BaseAuthentication):
    """Authenticate POS integrations using the X-API-Key header."""
    keyword = b"x-api-key"

    def authenticate(self, request):
        raw_key = request.headers.get("X-API-Key", "").strip()
        if not raw_key:
            return None
        try:
            key = OrganizationAPIKey.objects.select_related("user", "organization").get(
                key_digest=OrganizationAPIKey.digest(raw_key),
                revoked_at__isnull=True,
            )
        except OrganizationAPIKey.DoesNotExist as exc:
            raise AuthenticationFailed("Invalid or revoked API key.") from exc
        if not key.user.is_active or not key.organization_id or key.user.organization_id != key.organization_id:
            raise AuthenticationFailed("This API key is not linked to an active workspace user.")
        OrganizationAPIKey.objects.filter(pk=key.pk).update(last_used_at=timezone.now())
        return (key.user, key)

    def authenticate_header(self, request):
        return "X-API-Key"
