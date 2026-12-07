"""Clean the input dataset, train forecasting models, and save evaluation artifacts."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .generate_demo_data import generate
from .preprocessing import clean_dataset
from .forecasting import train_gradient_boosting, train_category_models

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "data" / "synthetic_daily_sales.csv"
DEFAULT_OUTPUT = ROOT / "artifacts"


def _train_prophet_benchmark(cleaned: pd.DataFrame, output_dir: Path, holdout_days: int = 28) -> dict:
    try:
        from prophet import Prophet
    except ImportError:
        return {"status": "skipped", "reason": "Prophet not installed; see requirements-models.txt"}
    from .forecasting import regression_metrics
    outputs = []
    failures: dict[str, str] = {}
    series_dir = output_dir / "prophet_models"
    series_dir.mkdir(parents=True, exist_ok=True)
    from prophet.serialize import model_to_json
    for sku, group in cleaned.groupby("sku", sort=True):
        group = group.sort_values("date")
        if len(group) < 90:
            failures[str(sku)] = "fewer than 90 complete daily observations"
            continue
        try:
            frame = pd.DataFrame({"ds": pd.to_datetime(group["date"]), "y": group["sales_quantity"].astype(float)})
            train_frame = frame.iloc[:-holdout_days]
            test_frame = frame.iloc[-holdout_days:]
            model = Prophet(weekly_seasonality=True, yearly_seasonality=(len(train_frame) >= 730), daily_seasonality=False)
            model.fit(train_frame)
            future = model.make_future_dataframe(periods=len(test_frame), freq="D", include_history=False)
            forecast = model.predict(future)
            predicted = np.maximum(0, forecast["yhat"].to_numpy(dtype=float))
            actual = test_frame["y"].to_numpy(dtype=float)
            outputs.extend(zip(actual.tolist(), predicted.tolist()))
            full_model = Prophet(weekly_seasonality=True, yearly_seasonality=(len(frame) >= 730), daily_seasonality=False)
            full_model.fit(frame)
            safe_name = str(sku).replace("/", "_").replace("\\", "_")
            (series_dir / f"{safe_name}.json").write_text(model_to_json(full_model), encoding="utf-8")
        except Exception as exc:
            failures[str(sku)] = f"{type(exc).__name__}: {exc}"
    trained_models = len(list(series_dir.glob("*.json")))
    if not outputs:
        return {"status": "skipped", "reason": "No SKU series could be evaluated with Prophet.", "series_failures": failures}
    actual, predicted = zip(*outputs)
    metrics = regression_metrics(list(actual), list(predicted))
    result = {"status": "trained", "metrics": metrics, "series_models": trained_models, "series_failures": failures}
    (output_dir / "prophet_metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def _train_optional_lstm(cleaned: pd.DataFrame, output_dir: Path) -> dict:
    try:
        from .optional_models import train_lstm_model
        return {"status": "trained", **train_lstm_model(cleaned, output_dir)}
    except Exception as exc:
        # Optional neural-model failures must be visible but should not prevent
        # the baseline/Gradient Boosting API from starting. A saved status and
        # trainer logs make a failed candidate explicit rather than silent.
        return {"status": "skipped", "reason": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=str(DEFAULT_INPUT), help="CSV with date, sku and sales_quantity columns")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--imputation", choices=["knn", "median", "mean"], default="knn")
    parser.add_argument("--assume-missing-zero", action="store_true", help="Fill only entirely absent SKU/date rows with zero activity; use only if your source export is complete. Missing/invalid target rows are never filled.")
    parser.add_argument("--include-prophet", action="store_true", help="Train and evaluate per-SKU Prophet candidates; requires requirements-models.txt.")
    parser.add_argument("--include-lstm", action="store_true", help="Train and evaluate the global TensorFlow LSTM candidate; requires requirements-models.txt.")
    parser.add_argument("--generate-demo", action="store_true", help="Generate a new complete synthetic dataset before training.")
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    input_path = Path(args.data)
    if args.generate_demo:
        generate(input_path)
    if not input_path.exists():
        parser.error(f"Dataset not found: {input_path}. Use --generate-demo to create the synthetic demo dataset.")
    cleaned, report = clean_dataset(input_path, output_dir, args.imputation, assume_missing_zero=args.assume_missing_zero)
    remaining = report.get("remaining_daily_gaps_by_sku", {})
    if remaining:
        preview = ", ".join(f"{sku}: {count}" for sku, count in list(remaining.items())[:8])
        parser.error(
            "Daily continuity is not complete for one or more SKUs (" + preview + "). "
            "Correct missing/invalid target rows. If omitted rows genuinely mean zero activity in a complete export, rerun with --assume-missing-zero."
        )
    metrics = train_gradient_boosting(cleaned, output_dir)
    # Requirement: preserve category-specific daily training datasets and model
    # bundles. Each category model still learns from individual SKU series, so
    # quantities such as kg, litres, and pieces are not incorrectly summed.
    category_results = train_category_models(cleaned, output_dir)
    metrics["category_training"] = category_results
    metrics["models_available"] = list(metrics.get("models_available", [])) + [
        "category_specific_gradient_boosting"
    ] if category_results.get("trained_categories", 0) else metrics.get("models_available", [])
    optional_results = {}
    if args.include_prophet:
        optional_results["prophet"] = _train_prophet_benchmark(cleaned, output_dir)
    else:
        optional_results["prophet"] = {"status": "not_requested", "instruction": "Run with --include-prophet and install requirements-models.txt to train Prophet candidates."}
    if args.include_lstm:
        optional_results["lstm"] = _train_optional_lstm(cleaned, output_dir)
    else:
        optional_results["lstm"] = {"status": "not_requested", "instruction": "Run with --include-lstm and install requirements-models.txt to train the LSTM candidate."}
    metrics["optional_training"] = optional_results
    (output_dir / "model_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps({
        "cleaning_report": str(output_dir / "cleaning_report.json"),
        "cleaned_dataset": str(output_dir / "cleaned_daily_sales.csv"),
        "model_artifact": str(output_dir / "demand_model.joblib"),
        "metrics": str(output_dir / "model_metrics.json"),
        "rows": int(len(cleaned)), "skus": int(cleaned["sku"].nunique()),
        "best_model": metrics["best_model"], "validation_metrics": metrics["metrics"],
        "optional_training": optional_results,
        "category_training": category_results,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
