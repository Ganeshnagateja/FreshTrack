"""FastAPI endpoints for demand forecast, waste-risk score, and reorder suggestions."""
from __future__ import annotations

import hmac
import json
import os
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import joblib
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from .forecasting import category_key, forecast_with_bundle
from .optional_models import prophet_forecast, lstm_forecast, compare_models_for_series

APP_DIR = Path(__file__).resolve().parent
ARTIFACT_DIR = Path(os.getenv("ML_ARTIFACT_DIR", APP_DIR.parent / "artifacts"))
MODEL_PATH = ARTIFACT_DIR / "demand_model.joblib"
METRICS_PATH = ARTIFACT_DIR / "model_metrics.json"
SERVICE_TOKEN = os.getenv("ML_SERVICE_TOKEN", "local-development-ml-token")

app = FastAPI(title="FreshTrack Prediction Service", version="1.0.0", description="Demand forecasting, explainable waste-risk assessment, and storage-aware reorder recommendations.")


def require_token(x_service_token: str | None = Header(default=None, alias="X-Service-Token")) -> None:
    if not x_service_token or not hmac.compare_digest(x_service_token, SERVICE_TOKEN):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid internal service token.")


def load_bundle():
    if not MODEL_PATH.exists():
        return None
    try:
        return joblib.load(MODEL_PATH)
    except Exception:
        return None


class SeriesPoint(BaseModel):
    date: date
    demand: float = Field(ge=0, allow_inf_nan=False)
    purchase_quantity: float = Field(default=0, ge=0, allow_inf_nan=False)
    waste_quantity: float = Field(default=0, ge=0, allow_inf_nan=False)


class ForecastRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=100)
    item_name: str = Field(min_length=1, max_length=160)
    unit: str = Field(min_length=1, max_length=8)
    category: str | None = Field(default=None, max_length=80)
    series: list[SeriesPoint] = Field(min_length=56, max_length=5000)
    horizon_days: int = Field(default=14, ge=1, le=28)
    model: Literal["auto", "lagged_gradient_boosting", "seasonal_naive", "prophet", "lstm"] = "auto"
    data_origin: Literal["workspace_history", "synthetic_demo"] = "workspace_history"

    @model_validator(mode="after")
    def verify_series_dates(self):
        dates = [p.date for p in self.series]
        if dates != sorted(dates) or len(dates) != len(set(dates)):
            raise ValueError("Series dates must be strictly increasing with no duplicates.")
        if len(dates) < 56:
            raise ValueError("At least 56 daily observations are required.")
        if any((current - previous).days != 1 for previous, current in zip(dates, dates[1:])):
            raise ValueError("Series dates must be consecutive daily observations. Resolve missing dates before forecasting.")
        return self


class ForecastPoint(BaseModel):
    date: date
    predicted_quantity: float = Field(ge=0, allow_inf_nan=False)
    lower_quantity: float = Field(ge=0, allow_inf_nan=False)
    upper_quantity: float = Field(ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def bounds_wrap_prediction(self):
        if not self.lower_quantity <= self.predicted_quantity <= self.upper_quantity:
            raise ValueError("Forecast interval must satisfy lower_quantity <= predicted_quantity <= upper_quantity.")
        return self


class WasteRiskRequest(BaseModel):
    today: date
    expiry_date: date | None = None
    stock_quantity: float = Field(ge=0, allow_inf_nan=False)
    forecast: list[ForecastPoint] = Field(min_length=1, max_length=28)

    @model_validator(mode="after")
    def forecast_dates_are_ordered(self):
        dates = [point.date for point in self.forecast]
        if dates != sorted(dates) or len(dates) != len(set(dates)):
            raise ValueError("Forecast dates must be strictly increasing and unique.")
        if any(day <= self.today for day in dates):
            raise ValueError("Waste-risk forecasts must contain future dates only; regenerate stale forecasts.")
        if any((current - previous).days != 1 for previous, current in zip(dates, dates[1:])):
            raise ValueError("Waste-risk forecast dates must be consecutive daily observations.")
        return self


class ReorderRequest(BaseModel):
    forecast: list[ForecastPoint] = Field(min_length=1, max_length=28)
    current_stock: float = Field(ge=0, allow_inf_nan=False)
    safety_stock: float = Field(default=0, ge=0, allow_inf_nan=False)
    incoming_stock: float = Field(default=0, ge=0, allow_inf_nan=False)
    lead_time_days: int = Field(default=2, ge=0, le=90)
    review_period_days: int = Field(default=7, ge=1, le=28)
    storage_capacity: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def forecast_dates_are_ordered(self):
        dates = [point.date for point in self.forecast]
        if dates != sorted(dates) or len(dates) != len(set(dates)):
            raise ValueError("Forecast dates must be strictly increasing and unique.")
        return self


def _weekly_summary(forecast: list[dict]) -> list[dict]:
    """Aggregate daily point forecasts into Monday-start calendar weeks.

    A horizon can begin/end mid-week, so each result reports days_covered and
    represents only forecast dates included in the chosen horizon.
    """
    buckets: dict[date, dict[str, float | int]] = {}
    for point in forecast:
        day = date.fromisoformat(point["date"])
        week_start = day.fromordinal(day.toordinal() - day.weekday())
        bucket = buckets.setdefault(week_start, {"predicted_quantity": 0.0, "days_covered": 0})
        bucket["predicted_quantity"] += float(point["predicted_quantity"])
        bucket["days_covered"] += 1
    return [
        {
            "week_start": week_start.isoformat(),
            "week_end": date.fromordinal(week_start.toordinal() + 6).isoformat(),
            "days_covered": int(values["days_covered"]),
            "predicted_quantity": round(float(values["predicted_quantity"]), 3),
        }
        for week_start, values in sorted(buckets.items())
    ]


@app.get("/health")
def health():
    bundle = load_bundle()
    metrics = _metric_bundle()
    optional_training = metrics.get("optional_training", {}) if isinstance(metrics, dict) else {}
    category_training = metrics.get("category_training", {}) if isinstance(metrics, dict) else {}
    prophet_metrics_path = ARTIFACT_DIR / "prophet_metrics.json"
    lstm_metrics_path = ARTIFACT_DIR / "lstm_metrics.json"
    return {
        "status": "ok" if bundle else "degraded",
        "service": "freshtrack-ml",
        "trained_model_available": bool(bundle),
        "model_version": bundle.get("model_version") if bundle else None,
        "optional_models": {
            "prophet": _prophet_available(),
            "lstm": _lstm_available(),
        },
        "optional_training": {
            "prophet": optional_training.get("prophet", {"status": "not_trained"}),
            "lstm": optional_training.get("lstm", {"status": "not_trained"}),
        },
        "benchmarks": {
            "prophet": prophet_metrics_path.exists(),
            "lstm": lstm_metrics_path.exists(),
        },
        "category_models": {
            "trained": category_training.get("trained_categories", 0),
            "available": bool(category_training.get("trained_categories", 0)),
        },
    }


def _prophet_available() -> bool:
    try:
        import prophet  # noqa: F401
        return True
    except Exception:
        return False


def _lstm_available() -> bool:
    if not (ARTIFACT_DIR / "lstm_global.keras").exists():
        return False
    try:
        import tensorflow  # noqa: F401
        return True
    except Exception:
        return False


def _load_category_bundle(category: str | None):
    if not category:
        return None
    path = ARTIFACT_DIR / "category_models" / category_key(category) / "demand_model.joblib"
    if not path.exists():
        return None
    try:
        bundle = joblib.load(path)
        return bundle if isinstance(bundle, dict) and "model" in bundle else None
    except Exception:
        return None


def _metric_bundle() -> dict:
    if not METRICS_PATH.exists():
        return {"status": "missing", "message": "Run python -m app.train to create model metrics."}
    try:
        return json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"status": "invalid", "message": "Model metrics could not be read."}


@app.get("/v1/model-metrics", dependencies=[Depends(require_token)])
def model_metrics():
    return _metric_bundle()


@app.post("/v1/forecast", dependencies=[Depends(require_token)])
def forecast(request: ForecastRequest):
    bundle = load_bundle()
    if bundle is None:
        raise HTTPException(status_code=503, detail="No trained model artifact is available. Run the training command first.")
    points = [{"date": point.date.isoformat(), "demand": point.demand, "purchase_quantity": point.purchase_quantity, "waste_quantity": point.waste_quantity} for point in request.series]
    try:
        if request.model == "prophet":
            output = prophet_forecast(points, request.horizon_days)
            selected_model = "prophet"
            model_version = "prophet-item-local-v1"
            model_basis = "item_history"
            model_warnings = ["Prophet was explicitly selected; this request does not benchmark it against the baseline."]
            validation = {"note": "Prophet was requested explicitly; a per-item holdout benchmark is not returned by this endpoint."}
        elif request.model == "lstm":
            output = lstm_forecast(points, request.horizon_days, ARTIFACT_DIR / "lstm_global.keras")
            selected_model = "lstm_global"
            model_version = "lstm-global-experimental-v1"
            model_basis = "bundled_lstm_global_model"
            model_warnings = ["LSTM is experimental; validate on a chronological holdout before operational use."]
            validation = {"note": "LSTM was requested explicitly; comparable recursive holdout metrics are not currently available through this endpoint."}
        else:
            preference = request.model if request.model in {"lagged_gradient_boosting", "seasonal_naive"} else "auto"
            category_bundle = _load_category_bundle(request.category)
            result = forecast_with_bundle(
                points, request.horizon_days, bundle, model_preference=preference,
                category_bundle=category_bundle,
            )
            output = result["forecast"]
            selected_model = result["model_name"]
            model_version = result.get("model_version", bundle.get("model_version", "unknown"))
            model_basis = result.get("model_basis", "item_history")
            model_warnings = result.get("model_warnings", [])
            validation = result["validation_metrics"]
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"sku": request.sku, "item_name": request.item_name, "category": request.category, "unit": request.unit,
            "model_name": selected_model, "model_version": model_version,
            "model_basis": model_basis, "model_warnings": model_warnings,
            "horizon_days": request.horizon_days, "history_points": len(points),
            "history_start": points[0]["date"], "history_end": points[-1]["date"],
            "validation_metrics": validation, "forecast": output,
            "weekly_summary": _weekly_summary(output)}


@app.post("/v1/model-comparison", dependencies=[Depends(require_token)])
def product_model_comparison(request: ForecastRequest):
    """Evaluate supported candidates on the same chronological product holdout."""
    bundle = load_bundle()
    if bundle is None:
        raise HTTPException(status_code=503, detail="No trained Gradient Boosting bundle is available.")
    series = [
        {"date": point.date.isoformat(), "demand": point.demand,
         "purchase_quantity": point.purchase_quantity, "waste_quantity": point.waste_quantity}
        for point in request.series
    ]
    try:
        return compare_models_for_series(
            series,
            bundle=bundle,
            lstm_model_path=ARTIFACT_DIR / "lstm_global.keras",
            data_origin=request.data_origin,
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/waste-risk", dependencies=[Depends(require_token)])
def waste_risk(request: WasteRiskRequest):
    """Return a definitive risk only when the forecast covers the complete expiry window."""
    if request.expiry_date is None:
        return {
            "assessable": False, "risk_score": None, "risk_level": "unknown",
            "days_until_expiry": None, "forecast_days_considered": 0,
            "forecast_sales_before_expiry": None, "projected_surplus_quantity": None,
            "forecast_window_limited": False, "reasons": ["missing_expiry_date"],
            "message": "An expiry date is required to assess time-to-expiry risk.",
        }

    days_left = (request.expiry_date - request.today).days
    forecast_by_date = {point.date: point for point in request.forecast}
    last_forecast_date = max(forecast_by_date)

    if days_left > 0:
        required_dates = [request.today + timedelta(days=offset) for offset in range(1, days_left + 1)]
        uncovered = [day for day in required_dates if day not in forecast_by_date]
        if uncovered:
            return {
                "assessable": False, "risk_score": None, "risk_level": "unknown",
                "days_until_expiry": days_left, "forecast_days_considered": len(required_dates) - len(uncovered),
                "forecast_sales_before_expiry": None, "projected_surplus_quantity": None,
                "forecast_window_limited": True,
                "reasons": ["risk_window_limited_to_forecast_horizon"],
                "message": (
                    f"Expiry is {days_left} days away, but the available forecast ends on "
                    f"{last_forecast_date.isoformat()}. Generate a longer forecast or review the item manually."
                ),
            }

    if days_left < 0:
        forecast_sales = 0.0
        urgency = 100.0
        reasons = ["item_is_expired"]
    elif days_left <= 1:
        forecast_sales = sum(point.predicted_quantity for day, point in forecast_by_date.items() if day <= request.expiry_date)
        urgency = 92.0
        reasons = ["expires_within_1_day"]
    elif days_left <= 3:
        forecast_sales = sum(point.predicted_quantity for day, point in forecast_by_date.items() if day <= request.expiry_date)
        urgency = 78.0
        reasons = ["expires_within_3_days"]
    elif days_left <= 7:
        forecast_sales = sum(point.predicted_quantity for day, point in forecast_by_date.items() if day <= request.expiry_date)
        urgency = 60.0
        reasons = ["expires_within_7_days"]
    elif days_left <= 14:
        forecast_sales = sum(point.predicted_quantity for day, point in forecast_by_date.items() if day <= request.expiry_date)
        urgency = 38.0
        reasons = ["expires_within_14_days"]
    else:
        forecast_sales = sum(point.predicted_quantity for day, point in forecast_by_date.items() if day <= request.expiry_date)
        urgency = 18.0
        reasons = []

    surplus = max(0.0, request.stock_quantity - forecast_sales)
    surplus_ratio = min(1.0, surplus / max(request.stock_quantity, 0.01)) if request.stock_quantity > 0 else 0.0
    score = 0.45 * urgency + 55.0 * surplus_ratio
    if request.stock_quantity <= 0:
        score = 0.0
    score = round(min(100.0, max(0.0, score)), 2)
    if score >= 78:
        level = "critical"
    elif score >= 58:
        level = "high"
    elif score >= 34:
        level = "moderate"
    else:
        level = "low"
    if surplus > 0.0001:
        reasons.append("projected_demand_below_on_hand_stock")
    if surplus_ratio >= 0.35:
        reasons.append("material_projected_surplus")
    return {
        "assessable": True, "risk_score": score, "risk_level": level,
        "days_until_expiry": days_left,
        "forecast_days_considered": sum(1 for day in forecast_by_date if day <= request.expiry_date),
        "forecast_sales_before_expiry": round(forecast_sales, 3),
        "projected_surplus_quantity": round(surplus, 3),
        "stock_quantity": request.stock_quantity, "unit": "same_as_inventory_item",
        "forecast_window_limited": False, "reasons": reasons,
        "method": "Deterministic rule-based score using expiry urgency and the forecast across the complete expiry window; not a calibrated probability.",
    }


@app.post("/v1/reorder-recommendation", dependencies=[Depends(require_token)])
def reorder_recommendation(request: ReorderRequest):
    use_days = min(len(request.forecast), max(1, request.lead_time_days + request.review_period_days))
    demand = sum(point.predicted_quantity for point in request.forecast[:use_days])
    target_stock = demand + request.safety_stock
    raw_suggestion = max(0.0, target_stock - request.current_stock - request.incoming_stock)
    suggested = raw_suggestion
    capacity_limited = False
    warnings = []
    if request.storage_capacity is not None:
        available_capacity = max(0.0, request.storage_capacity - request.current_stock - request.incoming_stock)
        if request.current_stock + request.incoming_stock > request.storage_capacity:
            warnings.append("current_and_incoming_stock_exceed_storage_capacity")
        if suggested > available_capacity:
            suggested = available_capacity
            capacity_limited = True
            warnings.append("suggestion_capped_by_storage_capacity")
    if request.lead_time_days + request.review_period_days > len(request.forecast):
        warnings.append("forecast_horizon_shorter_than_replenishment_period")
    return {"forecast_demand": round(demand, 3), "demand_window_days": use_days,
            "current_stock": request.current_stock, "incoming_stock": request.incoming_stock,
            "safety_stock": request.safety_stock, "target_stock": round(target_stock, 3),
            "raw_suggested_quantity": round(raw_suggestion, 3), "suggested_quantity": round(max(0.0, suggested), 3),
            "storage_capacity": request.storage_capacity, "capacity_limited": capacity_limited,
            "warnings": warnings, "method": "Deterministic inventory policy based on forecast demand, lead/review period, safety stock and storage capacity; no automatic purchase order is created."}
