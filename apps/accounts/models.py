from django.contrib.auth.models import AbstractUser
from django.db import models


class Organization(models.Model):
    class Kind(models.TextChoices):
        RESTAURANT = "restaurant", "Restaurant / food business"
        NGO = "ngo", "NGO / community kitchen"

    name = models.CharField(max_length=140)
    slug = models.SlugField(max_length=170, unique=True)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.RESTAURANT)
    address = models.CharField(max_length=220, blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    state = models.CharField(max_length=100, blank=True, default="")
    postal_code = models.CharField(max_length=16, blank=True, default="")
    contact_phone = models.CharField(max_length=24, blank=True, default="")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "organizations"

    def __str__(self):
        return self.name


class User(AbstractUser):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )

    @property
    def display_name(self):
        return self.get_full_name().strip() or self.username

    @property
    def portal_role(self):
        if self.is_superuser:
            return "admin"
        if self.organization_id and self.organization.kind == Organization.Kind.NGO:
            return "ngo"
        if self.organization_id and self.organization.kind == Organization.Kind.RESTAURANT:
            return "restaurant"
        return "unassigned"

    def __str__(self):
        return self.display_name
