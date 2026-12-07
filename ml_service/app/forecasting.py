"""Leakage-conscious daily demand forecasting.

Default model: a global HistGradientBoostingRegressor trained on lag/calendar
features, with a weekly seasonal-naive baseline. Optional Prophet/TensorFlow
adapters can be installed for additional model comparison during retraining.
"""
from __future__ import annotations

import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

FEATURE_COLUMNS = [
    "lag1_ratio", "lag7_ratio", "lag14_ratio", "lag28_ratio",
    "mean7_ratio", "mean14_ratio", "std7_ratio", "dow_sin", "dow_cos",
    "doy_sin", "doy_cos",
    # Historical purchasing and waste activity are lagged covariates. They are
    # expressed relative to recent demand so different product scales are not
    # summed together or treated as directly comparable quantities.
    "purchase_lag1_ratio", "purchase_lag7_ratio", "purchase_mean7_ratio",
    "waste_lag1_ratio", "waste_mean7_ratio",
]
LOOKBACK = 28
MIN_HISTORY = 56
DEFAULT_HORIZON = 14


def _features(
    history: list[float], target_day: date,
    purchase_history: list[float] | None = None,
    waste_history: list[float] | None = None,
) -> list[float]:
    values = np.asarray(history[-LOOKBACK:], dtype=float)
    if len(values) < LOOKBACK:
        raise ValueError(f"At least {LOOKBACK} preceding observations are needed to build lag features.")
    purchases = np.asarray((purchase_history or [])[-LOOKBACK:], dtype=float)
    waste = np.asarray((waste_history or [])[-LOOKBACK:], dtype=float)
    if len(purchases) < LOOKBACK:
        purchases = np.pad(purchases, (LOOKBACK - len(purchases), 0), constant_values=0.0)
    if len(waste) < LOOKBACK:
        waste = np.pad(waste, (LOOKBACK - len(waste), 0), constant_values=0.0)
    scale = max(float(np.mean(values)), 0.01)
    weekday_phase = 2 * math.pi * target_day.weekday() / 7
    year_day = target_day.timetuple().tm_yday
    year_phase = 2 * math.pi * year_day / 365.25
    # Cap flow ratios so a large one-off receipt does not dominate every split.
    ratio = lambda value: float(np.clip(max(0.0, value) / scale, 0.0, 20.0))
    return [
        float(values[-1] / scale), float(values[-7] / scale),
        float(values[-14] / scale), float(values[-28] / scale),
        float(np.mean(values[-7:]) / scale), float(np.mean(values[-14:]) / scale),
        float(np.std(values[-7:]) / scale), math.sin(weekday_phase), math.cos(weekday_phase),
        math.sin(year_phase), math.cos(year_phase),
        ratio(purchases[-1]), ratio(purchases[-7]), ratio(float(np.mean(purchases[-7:]))),
        ratio(waste[-1]), ratio(float(np.mean(waste[-7:]))),
    ]

def build_supervised(data: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray, pd.Series]:
    features: list[list[float]] = []
    targets: list[float] = []
    target_dates: list[pd.Timestamp] = []
    for _sku, group in data.sort_values("date").groupby("sku", sort=True):
        group = group.sort_values("date")
        values = group["sales_quantity"].astype(float).to_list()
        purchases = pd.to_numeric(group.get("purchase_quantity", 0), errors="coerce")
        waste = pd.to_numeric(group.get("waste_quantity", 0), errors="coerce")
        if not isinstance(purchases, pd.Series):
            purchases = pd.Series([0.0] * len(group), index=group.index)
        if not isinstance(waste, pd.Series):
            waste = pd.Series([0.0] * len(group), index=group.index)
        purchases = purchases.fillna(0).clip(lower=0).astype(float).to_list()
        waste = waste.fillna(0).clip(lower=0).astype(float).to_list()
        dates = pd.to_datetime(group["date"]).dt.date.to_list()
        if len(values) <= LOOKBACK:
            continue
        for index in range(LOOKBACK, len(values)):
            baseline = max(float(np.mean(values[index - LOOKBACK:index])), 0.01)
            features.append(_features(values[:index], dates[index], purchases[:index], waste[:index]))
            targets.append(max(0.0, values[index]) / baseline)
            target_dates.append(pd.Timestamp(dates[index]))
    x = pd.DataFrame(features, columns=FEATURE_COLUMNS)
    y = np.asarray(targets, dtype=float)
    dates = pd.Series(target_dates, name="target_date")
    return x, y, dates

def _predict_recursive(
    model: Any, history_values: list[float], start_day: date, horizon: int, *,
    baseline: bool = False, purchase_history: list[float] | None = None,
    waste_history: list[float] | None = None,
) -> list[float]:
    history = [max(0.0, float(value)) for value in history_values]
    purchases = [max(0.0, float(value)) for value in (purchase_history or [0.0] * len(history))]
    waste = [max(0.0, float(value)) for value in (waste_history or [0.0] * len(history))]
    # Pad legacy / incomplete callers to the target-series length. Training and
    # the API now send the flow covariates; zero is the explicit fallback.
    purchases = (purchases + [0.0] * len(history))[:len(history)]
    waste = (waste + [0.0] * len(history))[:len(history)]
    predictions = []
    for step in range(horizon):
        target_day = start_day + timedelta(days=step + 1)
        if baseline:
            prediction = history[-7] if len(history) >= 7 else float(np.mean(history))
        else:
            features = pd.DataFrame([_features(history, target_day, purchases, waste)], columns=FEATURE_COLUMNS)
            ratio = float(model.predict(features)[0])
            scale = max(float(np.mean(history[-LOOKBACK:])), 0.01)
            prediction = ratio * scale
        prediction = max(0.0, float(prediction))
        predictions.append(prediction)
        history.append(prediction)
        # Future receipts and waste are not scheduled in this system yet. The
        # recursive forecast therefore assumes no unrecorded future flow events;
        # the API output explicitly discloses this assumption.
        purchases.append(0.0)
        waste.append(0.0)
    return predictions

def regression_metrics(actual: list[float], predicted: list[float]) -> dict[str, float]:
    y = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    mae = float(mean_absolute_error(y, p))
    rmse = float(math.sqrt(mean_squared_error(y, p)))
    wape = float(np.sum(np.abs(y - p)) / max(float(np.sum(np.abs(y))), 1e-9) * 100.0)
    smape = float(np.mean(2 * np.abs(y - p) / np.maximum(np.abs(y) + np.abs(p), 1e-9)) * 100.0)
    return {"mae": round(mae, 4), "rmse": round(rmse, 4), "wape_percent": round(wape, 3), "smape_percent": round(smape, 3)}


def train_gradient_boosting(data: pd.DataFrame, output_dir: str | Path, holdout_days: int = 28) -> dict[str, Any]:
    """Train global lagged GB model, report recursive holdout metrics, save bundle."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    data = data.copy()
    data["date"] = pd.to_datetime(data["date"]).dt.date
    data = data.sort_values(["sku", "date"])
    x, y, target_dates = build_supervised(data)
    if len(x) < 100:
        raise ValueError("Not enough supervised rows to train. Provide at least 56 complete daily observations per SKU across the dataset.")
    max_date = max(data["date"])
    cutoff = max_date - timedelta(days=holdout_days)
    train_mask = target_dates.dt.date <= cutoff
    if int(train_mask.sum()) < 100 or not (~train_mask).any():
        raise ValueError("Not enough history to make a chronological holdout. Add more historical data.")
    regressor = HistGradientBoostingRegressor(
        loss="squared_error", learning_rate=0.07, max_iter=180,
        max_leaf_nodes=20, min_samples_leaf=25, l2_regularization=1.5,
        random_state=42,
    )
    regressor.fit(x.loc[train_mask], y[train_mask.to_numpy()])

    all_actual: list[float] = []
    all_gbm: list[float] = []
    all_naive: list[float] = []
    item_metrics = {}
    for sku, group in data.groupby("sku", sort=True):
        group = group.sort_values("date")
        train_group = group[group["date"] <= cutoff]
        test_group = group[group["date"] > cutoff]
        if len(train_group) < MIN_HISTORY or test_group.empty:
            continue
        horizon = min(holdout_days, len(test_group))
        history = train_group["sales_quantity"].astype(float).to_list()
        purchases = pd.to_numeric(train_group.get("purchase_quantity", 0), errors="coerce")
        waste = pd.to_numeric(train_group.get("waste_quantity", 0), errors="coerce")
        if not isinstance(purchases, pd.Series):
            purchases = pd.Series([0.0] * len(train_group), index=train_group.index)
        if not isinstance(waste, pd.Series):
            waste = pd.Series([0.0] * len(train_group), index=train_group.index)
        purchases = purchases.fillna(0).clip(lower=0).astype(float).to_list()
        waste = waste.fillna(0).clip(lower=0).astype(float).to_list()
        start_day = train_group["date"].iloc[-1]
        actual = test_group["sales_quantity"].astype(float).to_list()[:horizon]
        predicted = _predict_recursive(regressor, history, start_day, horizon, purchase_history=purchases, waste_history=waste)
        naive = _predict_recursive(None, history, start_day, horizon, baseline=True, purchase_history=purchases, waste_history=waste)
        all_actual.extend(actual)
        all_gbm.extend(predicted)
        all_naive.extend(naive)
        item_metrics[str(sku)] = {
            "gradient_boosting": regression_metrics(actual, predicted),
            "seasonal_naive": regression_metrics(actual, naive),
            "holdout_points": horizon,
        }
    if not all_actual:
        raise ValueError("No SKUs had enough history for the chronological holdout evaluation.")
    metrics = {
        "dataset_origin": str(data["data_origin"].mode().iloc[0]) if "data_origin" in data and not data["data_origin"].mode().empty else "imported",
        "training_rows": int(train_mask.sum()),
        "supervised_rows": int(len(x)),
        "series_count": int(data["sku"].nunique()),
        "date_start": str(min(data["date"])),
        "date_end": str(max(data["date"])),
        "holdout_start": str(cutoff + timedelta(days=1)),
        "holdout_end": str(max_date),
        "holdout_days": holdout_days,
        "metrics": {
            "lagged_gradient_boosting": regression_metrics(all_actual, all_gbm),
            "seasonal_naive": regression_metrics(all_actual, all_naive),
        },
        "per_series": item_metrics,
        "models_available": ["lagged_gradient_boosting", "seasonal_naive"],
        "optional_models": {"prophet": "per-SKU Prophet holdout candidates; see optional_training.prophet for training status and metrics", "lstm": "global sequence-model candidate; see optional_training.lstm for training status and metrics"},
        "target_integrity": "sales_quantity target values were never imputed; invalid/missing target rows were dropped during cleaning.",
    }
    gbm_wape = metrics["metrics"]["lagged_gradient_boosting"]["wape_percent"]
    naive_wape = metrics["metrics"]["seasonal_naive"]["wape_percent"]
    metrics["best_model"] = "lagged_gradient_boosting" if gbm_wape <= naive_wape else "seasonal_naive"
    metrics["best_model_selection_rule"] = "Lower aggregate WAPE on a chronological recursive holdout; seasonal-naive is retained if it is more accurate."

    # Refit on all labeled history only after holdout evaluation is complete.
    final_model = HistGradientBoostingRegressor(
        loss="squared_error", learning_rate=0.07, max_iter=180,
        max_leaf_nodes=20, min_samples_leaf=25, l2_regularization=1.5,
        random_state=42,
    )
    final_model.fit(x, y)
    residual = np.abs(np.asarray(all_actual) - np.asarray(all_gbm))
    interval_width = float(np.quantile(residual, 0.90)) if len(residual) else 0.0
    bundle = {
        "model": final_model, "feature_columns": FEATURE_COLUMNS, "lookback": LOOKBACK,
        "interval_width": max(0.0, interval_width), "model_version": "ft-demand-gbm-v1",
        "trained_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "dataset_origin": metrics["dataset_origin"],
    }
    joblib.dump(bundle, out / "demand_model.joblib", compress=3)
    metrics["interval_abs_error_p90"] = round(interval_width, 4)
    (out / "model_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def category_key(value: str) -> str:
    """Create a stable safe directory key from a food-category label."""
    import re
    value = re.sub(r"[^a-z0-9]+", "-", str(value).strip().lower()).strip("-")
    return value or "unknown"


def train_category_models(data: pd.DataFrame, output_dir: str | Path) -> dict[str, Any]:
    """Train category-specific model bundles without aggregating mixed units.

    Each category shard still contains individual SKU time series. Quantities are
    never summed across products with different units; the shared model learns
    normalized lag patterns from each SKU in that category. Categories with too
    little history are explicitly skipped in the report.
    """
    out = Path(output_dir)
    categories_dir = out / "category_models"
    categories_dir.mkdir(parents=True, exist_ok=True)
    shards_dir = out / "category_datasets"
    shards_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {}
    if "category" not in data.columns:
        return {"status": "skipped", "reason": "No category column in cleaned dataset.", "categories": {}}
    for category, group in data.groupby(data["category"].fillna("Unknown").astype(str), sort=True):
        key = category_key(category)
        group = group.sort_values(["sku", "date"]).copy()
        # Store an explicit per-category time-series dataset for audit/retraining.
        group.to_csv(shards_dir / f"{key}.csv", index=False, lineterminator="\n")
        try:
            metrics = train_gradient_boosting(group, categories_dir / key, holdout_days=28)
            model_path = categories_dir / key / "demand_model.joblib"
            bundle = joblib.load(model_path)
            bundle["model_version"] = f"ft-category-{key}-gbm-v1"
            bundle["category"] = str(category)
            bundle["category_key"] = key
            joblib.dump(bundle, model_path, compress=3)
            report[str(category)] = {
                "status": "trained", "category_key": key,
                "series_count": int(group["sku"].nunique()),
                "rows": int(len(group)), "best_model": metrics.get("best_model"),
                "metrics": metrics.get("metrics", {}),
                "dataset_origin": metrics.get("dataset_origin", "unknown"),
            }
        except (ValueError, KeyError) as exc:
            report[str(category)] = {"status": "skipped", "category_key": key, "rows": int(len(group)), "reason": str(exc)}
    trained = sum(1 for item in report.values() if item.get("status") == "trained")
    return {"status": "trained" if trained else "skipped", "trained_categories": trained,
            "category_count": len(report), "dataset_directory": str(shards_dir), "categories": report}


def _fit_local_model(
    values: list[float], dates: list[date], purchases: list[float] | None = None,
    waste: list[float] | None = None,
) -> Any | None:
    """Fit a product-specific model when there is sufficient history."""
    purchases = purchases or [0.0] * len(values)
    waste = waste or [0.0] * len(values)
    x_rows, y_rows = [], []
    for index in range(LOOKBACK, len(values)):
        scale = max(float(np.mean(values[index - LOOKBACK:index])), 0.01)
        x_rows.append(_features(values[:index], dates[index], purchases[:index], waste[:index]))
        y_rows.append(max(0.0, values[index]) / scale)
    if len(x_rows) < 40:
        return None
    model = HistGradientBoostingRegressor(
        loss="squared_error", learning_rate=0.06, max_iter=110,
        max_leaf_nodes=10, min_samples_leaf=max(4, min(12, len(x_rows) // 12)),
        l2_regularization=2.0, random_state=42,
    )
    model.fit(pd.DataFrame(x_rows, columns=FEATURE_COLUMNS), np.asarray(y_rows, dtype=float))
    return model

def forecast_with_bundle(series: list[dict[str, Any]], horizon_days: int, bundle: dict[str, Any], *,
                         model_preference: str = "auto", category_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    """Forecast one item and compare an item-local/category model with a baseline.

    The item-local model is preferred when sufficient workspace history exists. If
    it cannot be fitted, a category model may be used, with provenance warnings;
    the bundled global synthetic model is the last ML fallback.
    """
    parsed_dates = [date.fromisoformat(str(point["date"])[:10]) for point in series]
    values = [float(point["demand"]) for point in series]
    purchases = [max(0.0, float(point.get("purchase_quantity", 0.0) or 0.0)) for point in series]
    waste = [max(0.0, float(point.get("waste_quantity", 0.0) or 0.0)) for point in series]
    if len(series) < MIN_HISTORY:
        raise ValueError(f"At least {MIN_HISTORY} daily observations are required; received {len(series)}.")
    if any(not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("Demand values must be finite and non-negative.")
    if parsed_dates != sorted(parsed_dates) or len(set(parsed_dates)) != len(parsed_dates):
        raise ValueError("Series dates must be strictly increasing with no duplicates.")
    for previous, current in zip(parsed_dates, parsed_dates[1:]):
        if (current - previous).days != 1:
            raise ValueError("History has missing calendar dates. Explicitly fill known no-sale dates before forecasting.")
    last_day = parsed_dates[-1]
    holdout = min(28, max(7, min(14, len(values) // 5)))
    train_values = values[:-holdout]
    train_dates = parsed_dates[:-holdout]
    train_purchases = purchases[:-holdout]
    train_waste = waste[:-holdout]
    actual_holdout = values[-holdout:]
    train_end_day = train_dates[-1]
    local_model = _fit_local_model(train_values, train_dates, train_purchases, train_waste)
    fallback_bundle = category_bundle or bundle
    validation_model = local_model if local_model is not None else fallback_bundle["model"]
    model_pred = _predict_recursive(validation_model, train_values, train_end_day, holdout, purchase_history=train_purchases, waste_history=train_waste)
    naive_pred = _predict_recursive(None, train_values, train_end_day, holdout, baseline=True, purchase_history=train_purchases, waste_history=train_waste)
    gbm_metrics = regression_metrics(actual_holdout, model_pred)
    naive_metrics = regression_metrics(actual_holdout, naive_pred)
    if model_preference == "lagged_gradient_boosting":
        chosen = "local_lagged_gradient_boosting" if local_model is not None else "lagged_gradient_boosting"
    elif model_preference == "seasonal_naive":
        chosen = "seasonal_naive"
    else:
        if gbm_metrics["wape_percent"] <= naive_metrics["wape_percent"]:
            chosen = "local_lagged_gradient_boosting" if local_model is not None else "lagged_gradient_boosting"
        else:
            chosen = "seasonal_naive"
    if chosen == "seasonal_naive":
        predictions = _predict_recursive(None, values, last_day, horizon_days, baseline=True)
        validation = naive_metrics
        model_version = "weekly-seasonal-naive-v1"
        model_basis = "item_history"
        model_warnings = []
    else:
        final_model = _fit_local_model(values, parsed_dates, purchases, waste)
        if final_model is None and category_bundle is not None:
            final_model = category_bundle["model"]
            model_version = category_bundle.get("model_version", "ft-category-gbm-v1")
            model_basis = "category_history_model"
            model_warnings = ["uses_category_level_model_due_to_limited_item_history"]
            if category_bundle.get("dataset_origin") == "synthetic_demo":
                model_warnings.append("category_model_trained_on_synthetic_demo_data")
        elif final_model is None:
            final_model = bundle["model"]
            model_version = bundle.get("model_version", "ft-demand-gbm-v1")
            model_basis = "bundled_synthetic_global_model"
            model_warnings = ["uses_bundled_synthetic_global_model_due_to_limited_item_history"]
        else:
            model_version = "ft-item-local-gbm-v1"
            model_basis = "item_history"
            model_warnings = []
        predictions = _predict_recursive(final_model, values, last_day, horizon_days, purchase_history=purchases, waste_history=waste)
        validation = gbm_metrics
    if chosen != "seasonal_naive":
        model_warnings.append("future_purchase_and_waste_events_assumed_zero_until_receipts_are_scheduled")
    interval_bundle = category_bundle if model_basis == "category_history_model" and category_bundle is not None else bundle
    width = max(float(interval_bundle.get("interval_width", 0)), validation["mae"] * 1.28)
    forecast = []
    for i, prediction in enumerate(predictions, start=1):
        day = last_day + timedelta(days=i)
        forecast.append({
            "date": day.isoformat(), "predicted_quantity": round(max(0.0, prediction), 3),
            "lower_quantity": round(max(0.0, prediction - width), 3),
            "upper_quantity": round(max(0.0, prediction + width), 3),
        })
    return {
        "model_name": chosen, "model_version": model_version, "model_basis": model_basis,
        "model_warnings": model_warnings,
        "horizon_days": horizon_days, "history_points": len(values),
        "history_start": parsed_dates[0].isoformat(), "history_end": last_day.isoformat(),
        "validation_metrics": {"lagged_gradient_boosting": gbm_metrics, "seasonal_naive": naive_metrics},
        "selected_validation_metrics": validation, "forecast": forecast,
    }
