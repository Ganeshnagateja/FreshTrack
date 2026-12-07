import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("inventory", "0004_historical_records"),
    ]

    operations = [
        migrations.AddField(
            model_name="inventoryitem", name="safety_stock_quantity",
            field=models.DecimalField(decimal_places=3, default=0, max_digits=12),
        ),
        migrations.AddField(
            model_name="inventoryitem", name="storage_capacity",
            field=models.DecimalField(blank=True, decimal_places=3, help_text="Optional maximum on-hand quantity in the configured unit.", max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="inventoryitem", name="lead_time_days",
            field=models.PositiveSmallIntegerField(default=2, help_text="Typical delivery lead time in days."),
        ),
        migrations.AddConstraint(
            model_name="inventoryitem",
            constraint=models.CheckConstraint(condition=models.Q(("safety_stock_quantity__gte", 0)), name="inv_safety_stock_nonneg"),
        ),
        migrations.AddConstraint(
            model_name="inventoryitem",
            constraint=models.CheckConstraint(condition=models.Q(("storage_capacity__isnull", True), ("storage_capacity__gte", 0), _connector="OR"), name="inv_capacity_nonneg"),
        ),
        migrations.AddConstraint(
            model_name="inventoryitem",
            constraint=models.CheckConstraint(condition=models.Q(("lead_time_days__lte", 90)), name="inv_lead_time_max_90"),
        ),
        migrations.CreateModel(
            name="ForecastRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("model_name", models.CharField(max_length=80)),
                ("model_version", models.CharField(blank=True, max_length=80)),
                ("horizon_days", models.PositiveSmallIntegerField(default=14)),
                ("history_points", models.PositiveIntegerField(default=0)),
                ("history_start", models.DateField()),
                ("history_end", models.DateField()),
                ("validation_metrics", models.JSONField(blank=True, default=dict)),
                ("data_origin", models.CharField(default="workspace_history", max_length=24)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="forecast_runs", to=settings.AUTH_USER_MODEL)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="forecast_runs", to="inventory.inventoryitem")),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="forecast_runs", to="accounts.organization")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="forecastrun",
            constraint=models.CheckConstraint(condition=models.Q(("horizon_days__gte", 1), ("horizon_days__lte", 28)), name="forecast_horizon_1_28"),
        ),
        migrations.AddIndex(
            model_name="forecastrun",
            index=models.Index(fields=["organization", "-created_at"], name="forecast_org_created_idx"),
        ),
        migrations.CreateModel(
            name="DemandForecast",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("forecast_date", models.DateField()),
                ("predicted_quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("lower_quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("upper_quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("unit", models.CharField(choices=[("kg", "Kilograms (kg)"), ("g", "Grams (g)"), ("L", "Litres (L)"), ("ml", "Millilitres (ml)"), ("pcs", "Pieces"), ("box", "Boxes"), ("pack", "Packs")], max_length=8)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="demand_forecasts", to="inventory.inventoryitem")),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="points", to="inventory.forecastrun")),
            ],
            options={"ordering": ["forecast_date"]},
        ),
        migrations.AddConstraint(
            model_name="demandforecast",
            constraint=models.UniqueConstraint(fields=("run", "forecast_date"), name="uniq_forecast_run_date"),
        ),
        migrations.AddConstraint(
            model_name="demandforecast",
            constraint=models.CheckConstraint(condition=models.Q(("predicted_quantity__gte", 0)), name="fc_pred_nonneg"),
        ),
        migrations.AddConstraint(
            model_name="demandforecast",
            constraint=models.CheckConstraint(condition=models.Q(("lower_quantity__gte", 0)), name="fc_lower_nonneg"),
        ),
        migrations.AddConstraint(
            model_name="demandforecast",
            constraint=models.CheckConstraint(condition=models.Q(("upper_quantity__gte", 0)), name="fc_upper_nonneg"),
        ),
        migrations.AddConstraint(
            model_name="demandforecast",
            constraint=models.CheckConstraint(condition=models.Q(("lower_quantity__lte", models.F("predicted_quantity")), ("predicted_quantity__lte", models.F("upper_quantity"))), name="fc_bounds_consistent"),
        ),
        migrations.CreateModel(
            name="WasteRiskAssessment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("assessable", models.BooleanField(default=False)),
                ("risk_score", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True)),
                ("risk_level", models.CharField(choices=[("unknown", "Unknown"), ("low", "Low"), ("moderate", "Moderate"), ("high", "High"), ("critical", "Critical")], default="unknown", max_length=10)),
                ("days_until_expiry", models.IntegerField(blank=True, null=True)),
                ("forecast_sales_until_expiry", models.DecimalField(blank=True, decimal_places=3, max_digits=12, null=True)),
                ("projected_surplus_quantity", models.DecimalField(blank=True, decimal_places=3, max_digits=12, null=True)),
                ("forecast_window_limited", models.BooleanField(default=False)),
                ("reason_codes", models.JSONField(blank=True, default=list)),
                ("method_note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="waste_risk_assessments", to="inventory.inventoryitem")),
                ("run", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="risk_assessment", to="inventory.forecastrun")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="wasteriskassessment",
            constraint=models.CheckConstraint(condition=models.Q(("risk_score__isnull", True), ("risk_score__gte", 0), ("risk_score__lte", 100), _connector="OR"), name="risk_score_0_100"),
        ),
        migrations.AddIndex(
            model_name="wasteriskassessment",
            index=models.Index(fields=["item", "-created_at"], name="wasterisk_item_created_idx"),
        ),
        migrations.CreateModel(
            name="ReorderRecommendation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("current_stock", models.DecimalField(decimal_places=3, max_digits=12)),
                ("forecast_demand", models.DecimalField(decimal_places=3, max_digits=12)),
                ("safety_stock", models.DecimalField(decimal_places=3, max_digits=12)),
                ("suggested_quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("demand_window_days", models.PositiveSmallIntegerField(default=7)),
                ("storage_capacity", models.DecimalField(blank=True, decimal_places=3, max_digits=12, null=True)),
                ("capacity_limited", models.BooleanField(default=False)),
                ("warnings", models.JSONField(blank=True, default=list)),
                ("method_note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reorder_recommendations", to="inventory.inventoryitem")),
                ("run", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="reorder_recommendation", to="inventory.forecastrun")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="reorderrecommendation",
            constraint=models.CheckConstraint(condition=models.Q(("suggested_quantity__gte", 0)), name="reorder_suggest_nonneg"),
        ),
        migrations.AddIndex(
            model_name="reorderrecommendation",
            index=models.Index(fields=["item", "-created_at"], name="reorder_item_created_idx"),
        ),
    ]
