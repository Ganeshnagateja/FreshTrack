import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_organization_location"),
        ("inventory", "0009_donation_feedback_taste_rating"),
    ]

    operations = [
        migrations.CreateModel(
            name="NGOFoodRequirement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("food_keywords", models.CharField(blank=True, default="", help_text="Comma-separated foods or dietary terms, e.g. rice, vegetables, milk.", max_length=180)),
                ("min_quantity", models.DecimalField(decimal_places=3, default=0, max_digits=12)),
                ("max_quantity", models.DecimalField(blank=True, decimal_places=3, max_digits=12, null=True)),
                ("unit", models.CharField(choices=[("kg", "Kilograms (kg)"), ("g", "Grams (g)"), ("L", "Litres (L)"), ("ml", "Millilitres (ml)"), ("pcs", "Pieces"), ("box", "Boxes"), ("pack", "Packs")], default="kg", max_length=8)),
                ("radius_km", models.PositiveSmallIntegerField(default=25)),
                ("priority", models.PositiveSmallIntegerField(default=3, help_text="1 = highest priority, 5 = normal priority.")),
                ("is_active", models.BooleanField(default=True)),
                ("notes", models.CharField(blank=True, default="", max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("category", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="ngo_requirements", to="inventory.foodcategory")),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="food_requirements", to="accounts.organization")),
            ],
            options={"ordering": ["priority", "-updated_at"]},
        ),
        migrations.AddConstraint("ngofoodrequirement", models.CheckConstraint(condition=models.Q(("min_quantity__gte", 0)), name="ngo_need_min_qty_nonneg")),
        migrations.AddConstraint("ngofoodrequirement", models.CheckConstraint(condition=models.Q(("max_quantity__isnull", True)) | models.Q(("max_quantity__gte", models.F("min_quantity"))), name="ngo_need_max_gte_min")),
        migrations.AddConstraint("ngofoodrequirement", models.CheckConstraint(condition=models.Q(("radius_km__gte", 1), ("radius_km__lte", 500)), name="ngo_need_radius_1_500")),
        migrations.AddConstraint("ngofoodrequirement", models.CheckConstraint(condition=models.Q(("priority__gte", 1), ("priority__lte", 5)), name="ngo_need_priority_1_5")),
        migrations.AddIndex("ngofoodrequirement", models.Index(fields=["organization", "is_active", "priority"], name="ngo_need_org_active_idx")),
        migrations.CreateModel(
            name="PickupAppointment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("starts_at", models.DateTimeField()),
                ("ends_at", models.DateTimeField()),
                ("status", models.CharField(choices=[("proposed", "Awaiting confirmation"), ("confirmed", "Confirmed"), ("cancelled", "Cancelled"), ("completed", "Completed")], default="proposed", max_length=12)),
                ("confirmed_at", models.DateTimeField(blank=True, null=True)),
                ("note", models.CharField(blank=True, default="", max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("confirmed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="confirmed_pickup_appointments", to=settings.AUTH_USER_MODEL)),
                ("donor_organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="outgoing_pickup_appointments", to="accounts.organization")),
                ("listing", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="pickup_appointment", to="inventory.surpluslisting")),
                ("proposed_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="proposed_pickup_appointments", to=settings.AUTH_USER_MODEL)),
                ("recipient_organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="incoming_pickup_appointments", to="accounts.organization")),
            ],
            options={"ordering": ["starts_at"]},
        ),
        migrations.AddConstraint("pickupappointment", models.CheckConstraint(condition=models.Q(("ends_at__gt", models.F("starts_at"))), name="pickup_end_after_start")),
        migrations.AddIndex("pickupappointment", models.Index(fields=["status", "starts_at"], name="pickup_status_start_idx")),
        migrations.CreateModel(
            name="PickupScheduleEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("action", models.CharField(max_length=24)),
                ("starts_at", models.DateTimeField()),
                ("ends_at", models.DateTimeField()),
                ("note", models.CharField(blank=True, default="", max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="pickup_schedule_events", to=settings.AUTH_USER_MODEL)),
                ("appointment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="events", to="inventory.pickupappointment")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="PlatformNotification",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(default="update", max_length=32)),
                ("title", models.CharField(max_length=120)),
                ("message", models.CharField(max_length=400)),
                ("action_url", models.CharField(blank=True, default="", max_length=300)),
                ("read_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("appointment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="notifications", to="inventory.pickupappointment")),
                ("listing", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="notifications", to="inventory.surpluslisting")),
                ("organization", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="notifications", to="accounts.organization")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="platform_notifications", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex("platformnotification", models.Index(fields=["user", "read_at", "-created_at"], name="notify_user_read_created_idx")),
    ]
