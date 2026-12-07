from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import Organization, User


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "slug", "created_at")
    list_filter = ("kind", "created_at")
    search_fields = ("name", "slug")


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Workspace", {"fields": ("organization",)}),)
    list_display = ("username", "email", "organization", "is_staff", "is_superuser")
    list_filter = UserAdmin.list_filter + ("organization",)
