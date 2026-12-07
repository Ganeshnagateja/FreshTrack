import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("accounts", "0002_organization_kind"),
        ("inventory", "0007_surplus_marketplace"),
    ]

    operations = [
        migrations.AddField(
            model_name="reorderrecommendation",
            name="incoming_stock",
            field=models.DecimalField(decimal_places=3, default=0, max_digits=12),
        ),
        migrations.CreateModel(
            name="PurchaseCommitment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("expected_delivery_date", models.DateField()),
                ("reference", models.CharField(blank=True, default="", max_length=100)),
                ("note", models.CharField(blank=True, default="", max_length=240)),
                ("status", models.CharField(choices=[("pending", "Expected"), ("received", "Received"), ("cancelled", "Cancelled")], default="pending", max_length=12)),
                ("received_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_purchase_commitments", to=settings.AUTH_USER_MODEL)),
                ("received_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="received_purchase_commitments", to=settings.AUTH_USER_MODEL)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="purchase_commitments", to="inventory.inventoryitem")),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="purchase_commitments", to="accounts.organization")),
            ],
            options={"ordering": ["expected_delivery_date", "-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="purchasecommitment",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="purchase_commitment_quantity_positive"),
        ),
        migrations.AddIndex(
            model_name="purchasecommitment",
            index=models.Index(fields=["organization", "status", "expected_delivery_date"], name="purchase_org_status_due_idx"),
        ),
        migrations.CreateModel(
            name="DonationFeedback",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("food_condition_rating", models.PositiveSmallIntegerField()),
                ("packaging_rating", models.PositiveSmallIntegerField()),
                ("pickup_experience_rating", models.PositiveSmallIntegerField()),
                ("overall_rating", models.PositiveSmallIntegerField()),
                ("would_recommend", models.BooleanField(default=True)),
                ("needs_follow_up", models.BooleanField(default=False, help_text="Private flag for platform administrators; not shown as a public review label.")),
                ("comment", models.TextField(blank=True, default="", max_length=800)),
                ("moderation_status", models.CharField(choices=[("pending", "Pending moderation"), ("published", "Published"), ("hidden", "Hidden")], default="pending", max_length=12)),
                ("moderation_note", models.CharField(blank=True, default="", max_length=240)),
                ("moderated_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("donor_organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="donation_feedback_received", to="accounts.organization")),
                ("listing", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="feedback", to="inventory.surpluslisting")),
                ("moderated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="moderated_donation_feedback", to=settings.AUTH_USER_MODEL)),
                ("recipient_organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="donation_feedback_submitted", to="accounts.organization")),
                ("submitted_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="donation_feedback", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="donationfeedback",
            constraint=models.CheckConstraint(condition=models.Q(("food_condition_rating__gte", 1), ("food_condition_rating__lte", 5)), name="feedback_condition_rating_1_5"),
        ),
        migrations.AddConstraint(
            model_name="donationfeedback",
            constraint=models.CheckConstraint(condition=models.Q(("packaging_rating__gte", 1), ("packaging_rating__lte", 5)), name="feedback_packaging_rating_1_5"),
        ),
        migrations.AddConstraint(
            model_name="donationfeedback",
            constraint=models.CheckConstraint(condition=models.Q(("pickup_experience_rating__gte", 1), ("pickup_experience_rating__lte", 5)), name="feedback_pickup_rating_1_5"),
        ),
        migrations.AddConstraint(
            model_name="donationfeedback",
            constraint=models.CheckConstraint(condition=models.Q(("overall_rating__gte", 1), ("overall_rating__lte", 5)), name="feedback_overall_rating_1_5"),
        ),
        migrations.AddIndex(
            model_name="donationfeedback",
            index=models.Index(fields=["donor_organization", "moderation_status", "-created_at"], name="feedback_donor_status_idx"),
        ),
        migrations.AddIndex(
            model_name="donationfeedback",
            index=models.Index(fields=["recipient_organization", "-created_at"], name="feedback_recipient_idx"),
        ),
    ]
