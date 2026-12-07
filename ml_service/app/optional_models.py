"""Prophet and TensorFlow LSTM forecasting implementations.

The default Docker bootstrap installs and attempts to train these candidates,
alongside the compact Gradient Boosting model and weekly seasonal baseline.
Their actual training/evaluation status is recorded in ``model_metrics.json``;
API availability alone is not treated as evidence of model quality.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def prophet_forecast(series: list[dict[str, Any]], horizon_days: int) -> list[dict[str, Any]]:
    """Fit Prophet against the supplied product history and forecast daily demand."""
    try:
        from prophet import Prophet
    except ImportError as exc:
        raise RuntimeError("Prophet is not installed. Rebuild the ML service with ml_service/requirements-models.txt.") from exc
    frame = pd.DataFrame({"ds": [p["date"] for p in series], "y": [float(p["demand"]) for p in series]})
    if len(frame) < 56:
        raise ValueError("Prophet needs at least 56 daily observations for this project.")
    model = Prophet(
        weekly_seasonality=True,
        yearly_seasonality=(len(frame) >= 730),
        daily_seasonality=False,
        interval_width=0.80,
    )
    model.fit(frame)
    future = model.make_future_dataframe(periods=horizon_days, freq="D", include_history=False)
    forecast = model.predict(future)
    output = []
    for row in forecast.itertuples(index=False):
        predicted = max(0.0, float(row.yhat))
        lower = min(predicted, max(0.0, float(row.yhat_lower)))
        upper = max(predicted, max(0.0, float(row.yhat_upper)))
        output.append({
            "date": row.ds.strftime("%Y-%m-%d"),
            "predicted_quantity": round(predicted, 3),
            "lower_quantity": round(lower, 3),
            "upper_quantity": round(upper, 3),
        })
    return output


def _lstm_features(values: list[float], dates: list[pd.Timestamp], mean: float, std: float) -> np.ndarray:
    array = []
    for value, day in zip(values, dates):
        phase = 2 * np.pi * pd.Timestamp(day).dayofweek / 7.0
        array.append([(value - mean) / std, np.sin(phase), np.cos(phase)])
    return np.asarray(array, dtype=np.float32)


def _predict_lstm_recursive(model, history_values: list[float], history_dates: list[pd.Timestamp],
                            mean: float, std: float, horizon: int) -> list[float]:
    values = [max(0.0, float(value)) for value in history_values]
    dates = [pd.Timestamp(day) for day in history_dates]
    predictions: list[float] = []
    for _ in range(horizon):
        features = _lstm_features(values[-28:], dates[-28:], mean, std)[None, ...]
        normalized = float(model.predict(features, verbose=0).reshape(-1)[0])
        value = max(0.0, normalized * std + mean)
        predictions.append(value)
        values.append(value)
        dates.append(dates[-1] + pd.Timedelta(days=1))
    return predictions


def train_lstm_model(data: pd.DataFrame, output_dir: str | Path, *, epochs: int = 18,
                     seed: int = 42, holdout_days: int = 28) -> dict[str, Any]:
    """Train a global LSTM and evaluate it on a chronological final holdout.

    Every SKU is normalized using only its pre-holdout history. Target demand is
    never imputed. The last ``holdout_days`` are kept out of training and used for
    recursive forecast evaluation, so the reported metrics do not reuse training
    targets as validation results.
    """
    try:
        import tensorflow as tf
        from tensorflow import keras
    except ImportError as exc:
        raise RuntimeError("TensorFlow is not installed. Rebuild the ML service with ml_service/requirements-models.txt.") from exc

    required = {"date", "sku", "sales_quantity"}
    missing = sorted(required - set(data.columns))
    if missing:
        raise ValueError("LSTM input is missing required columns: " + ", ".join(missing))

    tf.keras.utils.set_random_seed(seed)
    frame = data.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame["sales_quantity"] = pd.to_numeric(frame["sales_quantity"], errors="coerce")
    frame = frame.dropna(subset=["date", "sku", "sales_quantity"])
    frame = frame[frame["sales_quantity"] >= 0].sort_values(["sku", "date"])
    if frame.empty:
        raise ValueError("No valid sales targets are available for LSTM training.")

    max_date = frame["date"].max()
    cutoff = max_date - pd.Timedelta(days=holdout_days)
    x_train: list[np.ndarray] = []
    y_train: list[float] = []
    x_val: list[np.ndarray] = []
    y_val: list[float] = []
    evaluation_series: list[dict[str, Any]] = []

    for sku, group in frame.groupby("sku", sort=True):
        group = group.drop_duplicates(subset=["date"], keep="last").sort_values("date")
        train_group = group[group["date"] <= cutoff]
        test_group = group[group["date"] > cutoff]
        values = train_group["sales_quantity"].astype(float).to_list()
        dates = train_group["date"].to_list()
        if len(values) <= 56 or test_group.empty:
            continue
        mean = float(np.mean(values))
        std = float(np.std(values)) or 1.0
        matrix = _lstm_features(values, dates, mean, std)
        sku_x, sku_y = [], []
        for idx in range(28, len(matrix)):
            sku_x.append(matrix[idx - 28:idx])
            sku_y.append(float(matrix[idx, 0]))
        if len(sku_x) < 20:
            continue
        # The final 10% of pre-holdout sequences for each SKU are validation
        # windows, keeping validation chronological within each product.
        split_at = max(1, int(len(sku_x) * 0.90))
        x_train.extend(sku_x[:split_at])
        y_train.extend(sku_y[:split_at])
        x_val.extend(sku_x[split_at:])
        y_val.extend(sku_y[split_at:])
        evaluation_series.append({
            "sku": str(sku), "train_values": values, "train_dates": dates,
            "mean": mean, "std": std,
            "test_values": test_group["sales_quantity"].astype(float).to_list()[:holdout_days],
        })

    if len(x_train) < 100 or len(x_val) < 10 or not evaluation_series:
        raise ValueError("Not enough per-product sequences for an LSTM train/validation/holdout split. Provide longer daily history across more SKUs.")

    x_train_arr = np.asarray(x_train, dtype=np.float32)
    y_train_arr = np.asarray(y_train, dtype=np.float32)
    x_val_arr = np.asarray(x_val, dtype=np.float32)
    y_val_arr = np.asarray(y_val, dtype=np.float32)
    model = keras.Sequential([
        keras.layers.Input(shape=(28, 3)),
        keras.layers.LSTM(32, dropout=0.05, recurrent_dropout=0.0),
        keras.layers.Dense(16, activation="relu"),
        keras.layers.Dense(1),
    ])
    model.compile(optimizer=keras.optimizers.Adam(learning_rate=0.001), loss="mse", metrics=["mae"])
    history = model.fit(
        x_train_arr, y_train_arr,
        validation_data=(x_val_arr, y_val_arr),
        epochs=epochs, batch_size=64, shuffle=False, verbose=0,
        callbacks=[keras.callbacks.EarlyStopping(monitor="val_loss", patience=4, restore_best_weights=True)],
    )

    actual_all: list[float] = []
    predicted_all: list[float] = []
    per_series: dict[str, Any] = {}
    for sample in evaluation_series:
        predictions = _predict_lstm_recursive(
            model, sample["train_values"], sample["train_dates"], sample["mean"], sample["std"],
            min(holdout_days, len(sample["test_values"])),
        )
        actual = sample["test_values"][:len(predictions)]
        actual_all.extend(actual)
        predicted_all.extend(predictions)
        # Metrics are emitted only after a holdout was held out from fitting.
        from .forecasting import regression_metrics
        per_series[sample["sku"]] = {
            **regression_metrics(actual, predictions), "holdout_points": len(actual)
        }

    from .forecasting import regression_metrics
    holdout_metrics = regression_metrics(actual_all, predicted_all)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    model.save(output / "lstm_global.keras")
    details = {
        "status": "trained", "model": "lstm_global", "seed": seed,
        "training_sequences": int(len(x_train_arr)), "validation_sequences": int(len(x_val_arr)),
        "products_evaluated": len(per_series), "holdout_days": holdout_days,
        "holdout_start": (cutoff + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
        "holdout_end": max_date.strftime("%Y-%m-%d"),
        "epochs_run": int(len(history.history.get("loss", []))),
        "final_train_loss": float(history.history["loss"][-1]),
        "final_validation_loss": float(history.history["val_loss"][-1]),
        "holdout_metrics": holdout_metrics,
        "per_series_holdout": per_series,
        "note": "Holdout metrics are recursive and chronological. Validate on real store history before operational use.",
    }
    (output / "lstm_training.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    (output / "lstm_metrics.json").write_text(json.dumps({"status": "trained", "metrics": holdout_metrics, "per_series": per_series}, indent=2), encoding="utf-8")
    return details


def lstm_forecast(series: list[dict[str, Any]], horizon_days: int, model_path: str | Path) -> list[dict[str, Any]]:
    """Run recursive daily predictions with the saved global LSTM artifact."""
    try:
        import tensorflow as tf
    except ImportError as exc:
        raise RuntimeError("TensorFlow is not installed. Rebuild the ML service with ml_service/requirements-models.txt.") from exc
    path = Path(model_path)
    if not path.exists():
        raise RuntimeError("LSTM model artifact is not trained yet. Run the full model training command first.")
    if len(series) < 56:
        raise ValueError("LSTM needs at least 56 daily observations.")
    model = tf.keras.models.load_model(path)
    dates = [pd.Timestamp(p["date"]) for p in series]
    values = [max(0.0, float(p["demand"])) for p in series]
    mean = float(np.mean(values))
    std = float(np.std(values)) or 1.0
    predictions = _predict_lstm_recursive(model, values, dates, mean, std, horizon_days)
    last_day = dates[-1]
    return [{
        "date": (last_day + pd.Timedelta(days=offset)).strftime("%Y-%m-%d"),
        "predicted_quantity": round(value, 3),
        "lower_quantity": round(max(0.0, value - std), 3),
        "upper_quantity": round(value + std, 3),
    } for offset, value in enumerate(predictions, start=1)]


def compare_models_for_series(
    series: list[dict[str, Any]], *, bundle: dict[str, Any],
    lstm_model_path: str | Path, data_origin: str = "workspace_history",
) -> dict[str, Any]:
    """Evaluate forecasting candidates against one identical chronological holdout.

    Prophet and product-local Gradient Boosting are fitted only on the training
    portion. The global LSTM can be evaluated as a transfer candidate on real
    workspace history; it is deliberately skipped for synthetic demo series to
    avoid presenting a potentially overlapping demo benchmark as independent.
    """
    from datetime import date
    from .forecasting import _fit_local_model, _predict_recursive, regression_metrics

    if len(series) < 100:
        return {
            "status": "insufficient_history", "holdout_days": 0, "models": [],
            "message": "At least 100 daily observations are required for a useful multi-model holdout comparison.",
        }
    dates = [date.fromisoformat(str(point["date"])[:10]) for point in series]
    if dates != sorted(dates) or len(set(dates)) != len(dates):
        raise ValueError("Model comparison requires strictly increasing unique dates.")
    if any((current - previous).days != 1 for previous, current in zip(dates, dates[1:])):
        raise ValueError("Model comparison requires a complete consecutive daily series.")

    holdout_days = min(28, max(14, min(28, len(series) // 8)))
    train = series[:-holdout_days]
    holdout = series[-holdout_days:]
    values = [max(0.0, float(point["demand"])) for point in train]
    purchases = [max(0.0, float(point.get("purchase_quantity", 0) or 0)) for point in train]
    waste = [max(0.0, float(point.get("waste_quantity", 0) or 0)) for point in train]
    train_dates = dates[:-holdout_days]
    actual = [max(0.0, float(point["demand"])) for point in holdout]
    start_day = train_dates[-1]
    models: list[dict[str, Any]] = []

    local_model = _fit_local_model(values, train_dates, purchases, waste)
    if local_model is not None:
        gbm_model = local_model
        gbm_label = "Product-specific Gradient Boosting"
        gbm_basis = "trained_on_product_training_split"
    else:
        gbm_model = bundle["model"]
        gbm_label = "Bundled Gradient Boosting"
        gbm_basis = "bundled_global_model_fallback"
    try:
        gbm_predictions = _predict_recursive(
            gbm_model, values, start_day, holdout_days,
            purchase_history=purchases, waste_history=waste,
        )
        models.append({
            "key": "gradient_boosting", "label": gbm_label, "status": "evaluated",
            "metrics": regression_metrics(actual, gbm_predictions),
            "training_basis": gbm_basis,
        })
    except Exception as exc:
        models.append({"key": "gradient_boosting", "label": "Gradient Boosting", "status": "skipped", "reason": str(exc)[:240]})

    try:
        naive_predictions = _predict_recursive(None, values, start_day, holdout_days, baseline=True,
                                               purchase_history=purchases, waste_history=waste)
        models.append({
            "key": "seasonal_naive", "label": "Weekly seasonal baseline", "status": "evaluated",
            "metrics": regression_metrics(actual, naive_predictions),
            "training_basis": "previous_week_same_weekday",
        })
    except Exception as exc:
        models.append({"key": "seasonal_naive", "label": "Weekly seasonal baseline", "status": "skipped", "reason": str(exc)[:240]})

    try:
        prophet_predictions = prophet_forecast(train, holdout_days)
        prophet_values = [float(point["predicted_quantity"]) for point in prophet_predictions]
        models.append({
            "key": "prophet", "label": "Prophet (fit on product history)", "status": "evaluated",
            "metrics": regression_metrics(actual, prophet_values),
            "training_basis": "trained_on_product_training_split",
        })
    except Exception as exc:
        models.append({"key": "prophet", "label": "Prophet", "status": "skipped", "reason": str(exc)[:240]})

    if data_origin == "synthetic_demo":
        models.append({
            "key": "lstm", "label": "Global LSTM", "status": "skipped",
            "reason": "Skipped for synthetic demo history because the bundled LSTM was trained on the same synthetic data family; this would not be an independent product holdout.",
        })
    else:
        try:
            lstm_predictions = lstm_forecast(train, holdout_days, lstm_model_path)
            models.append({
                "key": "lstm", "label": "Global LSTM (external evaluation)", "status": "evaluated",
                "metrics": regression_metrics(actual, [float(point["predicted_quantity"]) for point in lstm_predictions]),
                "training_basis": "bundled_synthetic_global_model_evaluated_on_workspace_holdout",
                "warning": "This LSTM was trained on the bundled synthetic dataset, not this restaurant's history. Treat this as a transfer check, not a product-local trained model.",
            })
        except Exception as exc:
            models.append({"key": "lstm", "label": "Global LSTM", "status": "skipped", "reason": str(exc)[:240]})

    evaluated = [model for model in models if model.get("status") == "evaluated" and model.get("metrics")]
    best = min(evaluated, key=lambda model: model["metrics"].get("wape_percent", float("inf"))) if evaluated else None
    return {
        "status": "evaluated" if evaluated else "partial",
        "holdout_days": holdout_days,
        "holdout_start": holdout[0]["date"],
        "holdout_end": holdout[-1]["date"],
        "evaluation_origin": data_origin,
        "models": models,
        "best_by_wape": best["key"] if best else None,
        "selection_note": "All evaluated candidates are scored against the same chronological holdout. Lower WAPE is better for this period; results do not guarantee future accuracy.",
    }
