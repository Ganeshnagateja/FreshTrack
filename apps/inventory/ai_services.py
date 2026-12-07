"""Tenant-aware orchestration between Django/PostgreSQL and the FastAPI ML service."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    DemandForecast, ForecastRun, HistoricalRecord, InventoryItem,
    PurchaseCommitment, ReorderRecommendation, WasteRiskAssessment,
)


class MLServiceError(Exception):
    """Readable upstream service/data-validation error for Django views and commands."""


def _json_request(path: str, payload: dict | None = None, *, timeout: int = 60, auth: bool = True) -> dict:
    url = f"{settings.ML_SERVICE_URL.rstrip('/')}{path}"
    headers = {"Accept": "application/json"}
    body = None
    if payload is not None:
        body = json.dumps(payload, allow_nan=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if auth:
        headers["X-Service-Token"] = settings.ML_SERVICE_TOKEN
    request = Request(url, data=body, headers=headers, method="POST" if payload is not None else "GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            content = response.read().decode("utf-8")
        return json.loads(content) if content else {}
    except HTTPError as exc:
        try:
            body_text = exc.read().decode("utf-8")
            detail = json.loads(body_text).get("detail", body_text)
        except Exception:
            detail = f"HTTP {exc.code}"
        raise MLServiceError(f"Prediction service rejected the request: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise MLServiceError("Prediction service is unavailable. Check that the ml-api container is healthy.") from exc
    except json.JSONDecodeError as exc:
        raise MLServiceError("Prediction service returned an invalid response.") from exc


def get_ml_health() -> dict:
    try:
        return _json_request("/health", auth=False, timeout=4)
    except MLServiceError as exc:
        return {"status": "unavailable", "message": str(exc), "trained_model_available": False}


def get_model_metrics() -> dict:
    try:
        return _json_request("/v1/model-metrics", auth=True, timeout=8)
    except MLServiceError as exc:
        return {"status": "unavailable", "message": str(exc)}


def build_item_sales_series(*, organization, item: InventoryItem, assume_missing_zero: bool = False) -> list[dict]:
    """Build a contiguous daily demand series plus historical receipt/waste covariates.

    Historical records are observations only: they never modify the current stock
    balance. Missing sales dates are filled with zero only when explicitly
    confirmed by the caller. Purchase and waste values are aggregated separately.
    """
    if item.organization_id != organization.pk:
        raise MLServiceError("The selected product does not belong to this workspace.")
    today = timezone.localdate()
    records = HistoricalRecord.objects.filter(
        organization=organization, item=item, record_date__lte=today,
    ).order_by("record_date", "pk")
    source_values = set(records.values_list("source", flat=True).distinct())
    if HistoricalRecord.Source.DEMO in source_values and len(source_values) > 1:
        raise MLServiceError(
            "This product mixes synthetic demo history with other historical sources. "
            "Use a separate demo SKU or remove synthetic records before producing an operational forecast."
        )

    type_to_field = {
        HistoricalRecord.RecordType.SALE: "demand",
        HistoricalRecord.RecordType.PURCHASE: "purchase_quantity",
        HistoricalRecord.RecordType.WASTE: "waste_quantity",
    }
    by_day: dict[date, dict[str, Decimal]] = defaultdict(lambda: {
        "demand": Decimal("0"),
        "purchase_quantity": Decimal("0"),
        "waste_quantity": Decimal("0"),
    })
    sale_dates: set[date] = set()
    for record in records.iterator(chunk_size=2000):
        if record.unit != item.unit:
            raise MLServiceError(
                f"Historical {record.get_record_type_display().lower()} for {item.name} use {record.unit}, "
                f"but the product is configured as {item.unit}. Correct the source data; no unit conversion is applied."
            )
        field = type_to_field[record.record_type]
        by_day[record.record_date][field] += record.quantity
        if field == "demand":
            sale_dates.add(record.record_date)
    if not sale_dates:
        raise MLServiceError("No historical sales exist for this product. Import dated sales records in Data Lab first.")

    first_date = min(sale_dates)
    latest_record_day = max(by_day)
    span_days = (latest_record_day - first_date).days + 1
    if span_days < 56:
        raise MLServiceError(f"Only {span_days} calendar days of historical activity are available. At least 56 daily observations are required; 90–365+ days are preferred.")

    missing_sale_days = []
    cursor = first_date
    while cursor <= today:
        if cursor not in sale_dates:
            missing_sale_days.append(cursor)
        cursor += timedelta(days=1)
    if missing_sale_days and not assume_missing_zero:
        preview = ", ".join(day.isoformat() for day in missing_sale_days[:5])
        suffix = " …" if len(missing_sale_days) > 5 else ""
        raise MLServiceError(
            f"Sales history has {len(missing_sale_days)} date(s) without a positive sales record from {first_date} through {today} "
            f"(for example {preview}{suffix}). Import a complete daily export, including known zero-sale days, "
            "or explicitly confirm that omitted dates mean zero sales."
        )
    stale_days = (today - max(sale_dates)).days
    if stale_days > 14 and not assume_missing_zero:
        raise MLServiceError(f"The latest recorded sale is {stale_days} days old. Import recent history or explicitly confirm a complete series with zero-sale dates.")

    series = []
    cursor = first_date
    while cursor <= today:
        daily = by_day.get(cursor, {})
        series.append({
            "date": cursor.isoformat(),
            "demand": float(daily.get("demand", Decimal("0"))),
            "purchase_quantity": float(daily.get("purchase_quantity", Decimal("0"))),
            "waste_quantity": float(daily.get("waste_quantity", Decimal("0"))),
        })
        cursor += timedelta(days=1)
    if len(series) < 56:
        raise MLServiceError("The cleaned daily series is shorter than the minimum forecasting history.")
    return series


def _decimal(value, *, default="0") -> Decimal:
    if value is None:
        value = default
    return Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def run_item_analysis(*, organization, item: InventoryItem, actor=None, horizon_days: int = 14,
                      model: str = "auto", assume_missing_zero: bool = False) -> ForecastRun:
    """Generate, score, compare and persist an analysis for the caller's workspace."""
    if item.organization_id != organization.pk:
        raise MLServiceError("The selected product does not belong to this workspace.")
    if horizon_days not in {7, 14, 28}:
        raise MLServiceError("Choose a forecast horizon of 7, 14, or 28 days.")

    today = timezone.localdate()
    series = build_item_sales_series(
        organization=organization, item=item, assume_missing_zero=assume_missing_zero,
    )
    series_end = date.fromisoformat(series[-1]["date"])
    if series_end != today:
        raise MLServiceError(
            f"The prepared sales series ends on {series_end:%d %b %Y}, not today. "
            "Import a complete recent daily export or confirm that omitted dates are genuine zero-sale days before forecasting."
        )

    source_values = set(HistoricalRecord.objects.filter(
        organization=organization, item=item, record_date__lte=today,
    ).values_list("source", flat=True).distinct())
    data_origin = "synthetic_demo" if source_values == {HistoricalRecord.Source.DEMO} else "workspace_history"
    sale_dates_count = HistoricalRecord.objects.filter(
        organization=organization, item=item,
        record_type=HistoricalRecord.RecordType.SALE, record_date__gte=date.fromisoformat(series[0]["date"]),
        record_date__lte=today,
    ).values("record_date").distinct().count()
    assumed_zero_days = max(0, len(series) - sale_dates_count)

    # Cover the selected horizon and the lead-time + review period, subject to
    # the service's hard maximum of 28 days.
    effective_horizon = min(28, max(horizon_days, item.lead_time_days + 7))
    forecast_response = _json_request("/v1/forecast", {
        "sku": item.sku or f"ITEM-{item.pk}", "item_name": item.name,
        "category": item.category.name if item.category_id else "Unknown", "unit": item.unit,
        "series": series, "horizon_days": effective_horizon, "model": model,
        "data_origin": data_origin,
    }, timeout=120)
    forecast_points = forecast_response.get("forecast", [])
    if len(forecast_points) != effective_horizon:
        raise MLServiceError("Prediction service returned an unexpected number of forecast rows.")
    expected_forecast_dates = [
        (today + timedelta(days=offset)).isoformat()
        for offset in range(1, effective_horizon + 1)
    ]
    returned_forecast_dates = [str(point.get("date", "")) for point in forecast_points]
    if returned_forecast_dates != expected_forecast_dates:
        raise MLServiceError(
            "The prediction service returned stale, missing, or out-of-order forecast dates. "
            "No analysis was saved. Refresh the service and generate the forecast again."
        )

    # A same-series holdout comparison makes model metrics meaningful for this
    # product. The ML service deliberately skips LSTM on synthetic demo history.
    comparison = {}
    comparison_error = None
    try:
        comparison = _json_request("/v1/model-comparison", {
            "sku": item.sku or f"ITEM-{item.pk}", "item_name": item.name,
            "category": item.category.name if item.category_id else "Unknown", "unit": item.unit,
            "series": series, "horizon_days": effective_horizon, "model": "auto",
            "data_origin": data_origin,
        }, timeout=240)
    except MLServiceError as exc:
        comparison_error = str(exc)

    risk_response = _json_request("/v1/waste-risk", {
        "today": today.isoformat(),
        "expiry_date": item.expiry_date.isoformat() if item.expiry_date else None,
        "stock_quantity": float(item.quantity),
        "forecast": forecast_points,
    })

    demand_window_days = min(effective_horizon, max(1, item.lead_time_days + 7))
    demand_window_end = today + timedelta(days=demand_window_days)
    incoming_stock = PurchaseCommitment.objects.filter(
        organization=organization,
        item=item,
        status=PurchaseCommitment.Status.PENDING,
        expected_delivery_date__gte=today,
        expected_delivery_date__lte=demand_window_end,
    ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    overdue_commitments = PurchaseCommitment.objects.filter(
        organization=organization,
        item=item,
        status=PurchaseCommitment.Status.PENDING,
        expected_delivery_date__lt=today,
    ).count()

    reorder_response = _json_request("/v1/reorder-recommendation", {
        "forecast": forecast_points,
        "current_stock": float(item.quantity),
        "safety_stock": float(item.safety_stock_quantity),
        "incoming_stock": float(incoming_stock),
        "lead_time_days": int(item.lead_time_days),
        "review_period_days": 7,
        "storage_capacity": float(item.storage_capacity) if item.storage_capacity is not None else None,
    })
    if overdue_commitments:
        reorder_response.setdefault("warnings", []).append("overdue_purchase_commitments_excluded_from_incoming_stock")

    selected_metrics = dict(forecast_response.get("validation_metrics", {}))
    model_name = forecast_response.get("model_name", "unknown")
    model_version = forecast_response.get("model_version", "unknown")
    selected_metrics["model_comparison"] = comparison
    selected_metrics["meta"] = {
        "input_data_origin": data_origin,
        "model_basis": forecast_response.get("model_basis", "unknown"),
        "model_warnings": forecast_response.get("model_warnings", []),
        "history_current_through": today.isoformat(),
        "assumed_zero_sales_days": assumed_zero_days if assume_missing_zero else 0,
        "model_comparison_error": comparison_error,
    }
    with transaction.atomic():
        run = ForecastRun.objects.create(
            organization=organization, item=item, created_by=actor,
            model_name=model_name, model_version=model_version,
            horizon_days=effective_horizon, history_points=len(series),
            history_start=date.fromisoformat(series[0]["date"]),
            history_end=series_end,
            validation_metrics=selected_metrics, data_origin=data_origin,
        )
        point_objects = []
        for point in forecast_points:
            predicted = _decimal(point["predicted_quantity"])
            lower = min(predicted, _decimal(point.get("lower_quantity", 0)))
            upper = max(predicted, _decimal(point.get("upper_quantity", predicted)))
            point_objects.append(DemandForecast(
                run=run, item=item, forecast_date=date.fromisoformat(point["date"]),
                predicted_quantity=predicted, lower_quantity=lower, upper_quantity=upper, unit=item.unit,
            ))
        DemandForecast.objects.bulk_create(point_objects)
        risk_assessable = bool(risk_response.get("assessable"))
        WasteRiskAssessment.objects.create(
            run=run, item=item, assessable=risk_assessable,
            risk_score=_decimal(risk_response["risk_score"], default="0").quantize(Decimal("0.01")) if risk_response.get("risk_score") is not None else None,
            risk_level=risk_response.get("risk_level", "unknown"),
            days_until_expiry=risk_response.get("days_until_expiry"),
            forecast_sales_until_expiry=_decimal(risk_response["forecast_sales_before_expiry"]) if risk_response.get("forecast_sales_before_expiry") is not None else None,
            projected_surplus_quantity=_decimal(risk_response["projected_surplus_quantity"]) if risk_response.get("projected_surplus_quantity") is not None else None,
            forecast_window_limited=bool(risk_response.get("forecast_window_limited")),
            reason_codes=risk_response.get("reasons", []),
            method_note=risk_response.get("method", risk_response.get("message", ""))[:240],
        )
        ReorderRecommendation.objects.create(
            run=run, item=item,
            current_stock=_decimal(reorder_response.get("current_stock")),
            incoming_stock=_decimal(reorder_response.get("incoming_stock", incoming_stock)),
            forecast_demand=_decimal(reorder_response.get("forecast_demand")),
            safety_stock=_decimal(reorder_response.get("safety_stock")),
            suggested_quantity=_decimal(reorder_response.get("suggested_quantity")),
            demand_window_days=int(reorder_response.get("demand_window_days", demand_window_days)),
            storage_capacity=_decimal(reorder_response["storage_capacity"]) if reorder_response.get("storage_capacity") is not None else None,
            capacity_limited=bool(reorder_response.get("capacity_limited")),
            warnings=reorder_response.get("warnings", []),
            method_note=reorder_response.get("method", "")[:240],
        )
    return run
