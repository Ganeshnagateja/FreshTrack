from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from app.main import SERVICE_TOKEN, app

client = TestClient(app)


def make_series(days=180, *, sku="TEST-001"):
    dates = pd.date_range("2025-01-01", periods=days, freq="D")
    return [
        {
            "date": day.strftime("%Y-%m-%d"),
            "demand": float(8 + (idx % 7) + (idx % 5) * 0.3),
            "purchase_quantity": float(3 if idx % 10 == 0 else 0),
            "waste_quantity": float(1 if idx % 13 == 0 else 0),
        }
        for idx, day in enumerate(dates)
    ]


def test_health_reports_bundled_model():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["trained_model_available"] is True


def test_internal_endpoints_require_service_token():
    response = client.post("/v1/forecast", json={
        "sku": "TEST-001", "item_name": "Test", "unit": "kg", "series": make_series(), "horizon_days": 7,
    })
    assert response.status_code == 401


def test_forecast_returns_nonnegative_daily_predictions():
    response = client.post("/v1/forecast", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "sku": "TEST-001", "item_name": "Test", "unit": "kg", "series": make_series(), "horizon_days": 7,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["forecast"]) == 7
    assert body["weekly_summary"]
    assert sum(row["days_covered"] for row in body["weekly_summary"]) == 7
    assert round(sum(row["predicted_quantity"] for row in body["weekly_summary"]), 3) == round(sum(row["predicted_quantity"] for row in body["forecast"]), 3)
    assert body["model_name"] in {"local_lagged_gradient_boosting", "lagged_gradient_boosting", "seasonal_naive"}
    assert all(row["predicted_quantity"] >= 0 for row in body["forecast"])
    assert all(row["lower_quantity"] <= row["predicted_quantity"] <= row["upper_quantity"] for row in body["forecast"])
    assert "wape_percent" in body["validation_metrics"]["seasonal_naive"]


def test_forecast_rejects_missing_dates():
    series = make_series()
    del series[80]
    response = client.post("/v1/forecast", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "sku": "TEST-001", "item_name": "Test", "unit": "kg", "series": series, "horizon_days": 7,
    })
    assert response.status_code == 422


def test_waste_risk_is_bounded_and_explainable():
    forecast = [
        {"date": day.strftime("%Y-%m-%d"), "predicted_quantity": 2.0, "lower_quantity": 1.0, "upper_quantity": 3.0}
        for day in pd.date_range("2026-10-26", periods=7, freq="D")
    ]
    response = client.post("/v1/waste-risk", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "today": "2026-10-25", "expiry_date": "2026-10-27", "stock_quantity": 30, "forecast": forecast,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert 0 <= body["risk_score"] <= 100
    assert body["risk_level"] in {"low", "moderate", "high", "critical"}
    assert body["forecast_days_considered"] == 2
    assert body["forecast_sales_before_expiry"] == 4.0
    assert body["projected_surplus_quantity"] == 26.0
    assert body["reasons"]


def test_missing_expiry_is_marked_unassessable_not_fabricated():
    forecast = [
        {"date": day.strftime("%Y-%m-%d"), "predicted_quantity": 2.0, "lower_quantity": 1.0, "upper_quantity": 3.0}
        for day in pd.date_range("2026-10-26", periods=7, freq="D")
    ]
    response = client.post("/v1/waste-risk", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "today": "2026-10-25", "expiry_date": None, "stock_quantity": 30, "forecast": forecast,
    })
    assert response.status_code == 200
    assert response.json()["assessable"] is False
    assert response.json()["risk_score"] is None


def test_reorder_is_capped_at_capacity_and_never_negative():
    forecast = [
        {"date": day.strftime("%Y-%m-%d"), "predicted_quantity": 10.0, "lower_quantity": 8.0, "upper_quantity": 12.0}
        for day in pd.date_range("2026-10-26", periods=7, freq="D")
    ]
    response = client.post("/v1/reorder-recommendation", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "forecast": forecast, "current_stock": 20, "safety_stock": 5,
        "incoming_stock": 2, "lead_time_days": 2, "review_period_days": 7,
        "storage_capacity": 25,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["suggested_quantity"] == 3
    assert body["capacity_limited"] is True
    assert body["incoming_stock"] == 2
    assert body["forecast_demand"] == 70
    assert body["raw_suggested_quantity"] == 53
    assert body["suggested_quantity"] >= 0


def test_short_history_marks_synthetic_global_fallback_explicitly():
    response = client.post("/v1/forecast", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "sku": "SHORT-001", "item_name": "Short History Product", "unit": "kg",
        "series": make_series(days=56), "horizon_days": 7, "model": "lagged_gradient_boosting",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["model_basis"] == "bundled_synthetic_global_model"
    assert body["model_warnings"]
    assert body["model_version"] == "ft-demand-gbm-v1"


def test_risk_beyond_forecast_horizon_is_not_given_a_low_score():
    forecast = [
        {"date": day.strftime("%Y-%m-%d"), "predicted_quantity": 2.0, "lower_quantity": 1.0, "upper_quantity": 3.0}
        for day in pd.date_range("2026-10-26", periods=7, freq="D")
    ]
    response = client.post("/v1/waste-risk", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "today": "2026-10-25", "expiry_date": "2026-11-05", "stock_quantity": 30, "forecast": forecast,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assessable"] is False
    assert body["risk_score"] is None
    assert body["risk_level"] == "unknown"
    assert body["forecast_window_limited"] is True
    assert body["reasons"] == ["risk_window_limited_to_forecast_horizon"]


def test_risk_endpoint_rejects_forecast_dates_that_are_not_future():
    forecast = [
        {"date": day.strftime("%Y-%m-%d"), "predicted_quantity": 2.0, "lower_quantity": 1.0, "upper_quantity": 3.0}
        for day in pd.date_range("2026-10-25", periods=7, freq="D")
    ]
    response = client.post("/v1/waste-risk", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "today": "2026-10-25", "expiry_date": "2026-10-27", "stock_quantity": 30, "forecast": forecast,
    })
    assert response.status_code == 422


def test_product_model_comparison_uses_same_holdout_and_skips_demo_lstm_transfer_check():
    response = client.post("/v1/model-comparison", headers={"X-Service-Token": SERVICE_TOKEN}, json={
        "sku": "DEMO-TEST-001", "item_name": "Demo comparison", "unit": "kg",
        "series": make_series(days=180), "horizon_days": 14, "data_origin": "synthetic_demo",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] in {"evaluated", "partial"}
    assert body["holdout_days"] >= 14
    assert body["holdout_start"] and body["holdout_end"]
    keys = {model["key"] for model in body["models"]}
    assert {"gradient_boosting", "seasonal_naive", "prophet", "lstm"}.issubset(keys)
    lstm_result = next(model for model in body["models"] if model["key"] == "lstm")
    assert lstm_result["status"] == "skipped"
