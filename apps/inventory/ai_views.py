"""Tenant-scoped views for the predictive analytics milestone."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import tenant_required
from .ai_services import MLServiceError, get_ml_health, get_model_metrics, run_item_analysis
from .forms import DemandAnalysisForm
from .models import ForecastRun, HistoricalRecord, InventoryItem
from django.utils import timezone


@tenant_required
def ai_dashboard(request):
    organization = request.user.organization
    health = get_ml_health()
    form = DemandAnalysisForm(organization=organization, available_models=health.get("optional_models", {}))
    runs = ForecastRun.objects.filter(organization=organization).select_related("item", "created_by")[:12]
    sales = HistoricalRecord.objects.filter(organization=organization, record_type=HistoricalRecord.RecordType.SALE)
    history_summary = {
        "sales_records": sales.count(),
        "products_with_sales": sales.values("item_id").distinct().count(),
        "recorded_dates": sales.values("record_date").distinct().count(),
        "eligible_items": InventoryItem.objects.filter(organization=organization, status=InventoryItem.Status.ACTIVE,
            historical_records__record_type=HistoricalRecord.RecordType.SALE).distinct().count(),
        "synthetic_sales_records": sales.filter(source=HistoricalRecord.Source.DEMO).count(),
        "non_demo_sales_records": sales.exclude(source=HistoricalRecord.Source.DEMO).count(),
    }
    metrics = get_model_metrics() if health.get("trained_model_available") else {}
    selected_metrics = (metrics.get("metrics") or {}) if isinstance(metrics, dict) else {}
    best_model = metrics.get("best_model", "not trained") if isinstance(metrics, dict) else "not trained"
    best_model_metric = selected_metrics.get(best_model, {}) if isinstance(selected_metrics, dict) else {}
    best_model_wape = best_model_metric.get("wape_percent")
    best_model_label = {
        "lagged_gradient_boosting": "Lagged Gradient Boosting",
        "seasonal_naive": "Weekly seasonal baseline",
    }.get(best_model, best_model)
    return render(request, "inventory/ai_dashboard.html", {
        "active_nav": "forecasts", "form": form, "runs": runs,
        "history_summary": history_summary, "ml_health": health,
        "model_metrics": metrics, "selected_metrics": selected_metrics,
        "best_model": best_model, "best_model_label": best_model_label,
        "best_model_wape": best_model_wape,
    })


@tenant_required
@require_POST
def generate_ai_analysis(request):
    organization = request.user.organization
    health = get_ml_health()
    form = DemandAnalysisForm(request.POST, organization=organization, available_models=health.get("optional_models", {}))
    if not form.is_valid():
        errors = "; ".join(f"{field}: {', '.join(messages_list)}" for field, messages_list in form.errors.items())
        messages.error(request, errors or "Correct the analysis form and try again.")
        return redirect("ai_dashboard")
    try:
        run = run_item_analysis(
            organization=organization, item=form.cleaned_data["item"], actor=request.user,
            horizon_days=form.cleaned_data["horizon_days"], model=form.cleaned_data["model"],
            assume_missing_zero=form.cleaned_data["assume_missing_zero"],
        )
    except MLServiceError as exc:
        messages.error(request, str(exc))
        return redirect("ai_dashboard")
    messages.success(request, f"Forecast, waste-risk assessment and reorder recommendation generated for {run.item.name}.")
    return redirect("ai_run_detail", pk=run.pk)


@tenant_required
def ai_run_detail(request, pk: int):
    run = get_object_or_404(
        ForecastRun.objects.filter(organization=request.user.organization).select_related("item", "created_by")
        .prefetch_related("points"), pk=pk,
    )
    risk = getattr(run, "risk_assessment", None)
    recommendation = getattr(run, "reorder_recommendation", None)
    points = list(run.points.all())
    max_quantity = max((float(point.upper_quantity) for point in points), default=1.0) or 1.0
    weekly_buckets = defaultdict(lambda: {"predicted_quantity": Decimal("0"), "days_covered": 0})
    for point in points:
        point.bar_width = max(3, min(100, round(float(point.predicted_quantity) / max_quantity * 100)))
        week_start = point.forecast_date - timedelta(days=point.forecast_date.weekday())
        weekly_buckets[week_start]["predicted_quantity"] += point.predicted_quantity
        weekly_buckets[week_start]["days_covered"] += 1
    weekly_summary = [
        {
            "week_start": week_start,
            "week_end": week_start + timedelta(days=6),
            "days_covered": values["days_covered"],
            "predicted_quantity": values["predicted_quantity"],
        }
        for week_start, values in sorted(weekly_buckets.items())
    ]
    today = timezone.localdate()
    data_age_days = max(0, (today - run.history_end).days)
    elapsed_forecast_days = sum(1 for point in points if point.forecast_date < today)
    reason_labels = {
        "missing_expiry_date": ("Expiry date is missing", "Add a verified expiry date before using expiry-linked risk scoring."),
        "risk_window_limited_to_forecast_horizon": ("Expiry is beyond the forecast window", "The forecast does not cover every day up to expiry. No definitive waste-risk score is displayed."),
        "item_is_expired": ("Item is already expired", "Stop distribution and follow your organisation's food-safety procedure."),
        "expires_within_1_day": ("Expires within one day", "Review the item immediately because its remaining shelf life is very short."),
        "expires_within_3_days": ("Expires within three days", "Prioritise sale, use or safe redistribution before expiry."),
        "expires_within_7_days": ("Expires within seven days", "Monitor demand and stock closely during the remaining shelf life."),
        "expires_within_14_days": ("Expires within fourteen days", "Review stock levels against demand before the expiry date."),
        "projected_demand_below_on_hand_stock": ("Forecast demand is below current stock", "The projected sales quantity is lower than the on-hand stock in the assessed expiry window."),
        "material_projected_surplus": ("Material surplus is projected", "A notable share of current stock may remain unsold before expiry."),
    }
    risk_reasons = [
        {"code": code, "label": reason_labels.get(code, (code.replace("_", " ").capitalize(), ""))[0],
         "description": reason_labels.get(code, ("", ""))[1]}
        for code in (risk.reason_codes if risk else [])
    ]
    warning_labels = {
        "suggestion_capped_by_storage_capacity": "The suggested order was capped by the storage capacity configured for this item.",
        "current_and_incoming_stock_exceed_storage_capacity": "Current plus incoming stock already exceeds configured storage capacity.",
        "overdue_purchase_commitments_excluded_from_incoming_stock": "Overdue purchase commitments were excluded because they are not confirmed as arriving.",
        "forecast_horizon_shorter_than_replenishment_period": "The forecast horizon is shorter than the lead-time plus review period; the recommendation uses only available forecast days.",
        "incoming_stock_not_tracked_assumed_zero": "Incoming deliveries were not tracked when this older recommendation was generated; zero inbound stock was assumed.",
    }
    reorder_warnings = [
        {"code": code, "label": warning_labels.get(code, code.replace("_", " ").capitalize())}
        for code in (recommendation.warnings if recommendation else [])
    ]
    metrics_meta = run.validation_metrics.get("meta", {}) if isinstance(run.validation_metrics, dict) else {}
    model_comparison = run.validation_metrics.get("model_comparison", {}) if isinstance(run.validation_metrics, dict) else {}
    return render(request, "inventory/ai_run_detail.html", {
        "active_nav": "forecasts", "run": run, "risk": risk,
        "recommendation": recommendation, "points": points, "weekly_summary": weekly_summary,
        "today": today, "data_age_days": data_age_days,
        "forecast_has_elapsed_days": elapsed_forecast_days > 0,
        "elapsed_forecast_days": elapsed_forecast_days,
        "risk_reasons": risk_reasons, "reorder_warnings": reorder_warnings,
        "metrics_meta": metrics_meta, "model_comparison": model_comparison,
    })
