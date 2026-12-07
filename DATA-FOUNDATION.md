# Milestone 2 — Data Foundation and AI Waste Prediction

This document describes the current Weeks 3–4 implementation in FreshTrack Signal Desk.

## Implemented data pipeline

- Tenant-scoped historical sales, purchase/receipt, and waste observations in PostgreSQL.
- Manual entry and event-level CSV import with validation and row-level errors.
- Daily and Monday-start weekly dataset aggregation.
- KNN, mean, or median imputation choices for missing optional numeric covariates.
- Imputation provenance flags and a JSON cleaning report.
- Missing/invalid/negative `sales_quantity` targets are not fabricated: the rows are dropped and reported. The target field is never imputed.
- Synthetic sample dataset with 13,140 complete daily rows, 12 food SKUs, and three years of data. It is labelled `synthetic_demo` and is not real merchant data.

## Implemented model and prediction service

- A trained scikit-learn `HistGradientBoostingRegressor` using normalized demand lags and calendar features.
- A weekly seasonal-naive baseline evaluated side-by-side with the ML model.
- Chronological, recursive 28-day holdout evaluation; the model is compared to the baseline without randomly shuffling dates.
- For a workspace product with enough historical observations, the FastAPI service fits a product-local model and chooses between that model and weekly seasonal-naive according to recent holdout WAPE.
- For insufficient item history, the response marks any bundled synthetic-global-model fallback. The UI shows a warning not to use it as an operational forecast.
- Forecast horizon of 1–28 days, with the Django UI offering 7, 14, or 28 days.
- Approximate non-negative prediction intervals derived from holdout errors. They are not calibrated guarantees.
- Deterministic expiry-risk score (0–100) combining time-to-expiry and predicted surplus, with reason codes. It is explicitly not a calibrated probability of waste.
- Reorder recommendation based on forecast demand over lead time plus review window, safety stock, current stock, and optional storage capacity. Incoming stock defaults to zero because planned inbound commitments are not currently stored. It never issues a purchase order.
- Django persists forecast runs, daily forecasts, evaluation metrics, input provenance, risk assessments, and reorder recommendations in PostgreSQL.
- FastAPI service health, model-metrics, forecast, waste-risk, and reorder endpoints. Internal endpoints require `X-Service-Token`.
- Daily batch management command and a separate scheduler service, default schedule 03:15 Asia/Kolkata. Manual batch command is available.

## Synthetic benchmark (demo data only)

| Model / baseline | MAE | RMSE | WAPE | sMAPE |
|---|---:|---:|---:|---:|
| Lagged Gradient Boosting | 2.3546 | 3.3870 | 11.395% | 11.626% |
| Weekly seasonal naive | 3.1750 | 4.3290 | 15.365% | 15.698% |

This is a chronological 28-day holdout over synthetic sample sales. These numbers are not a measure of expected real-store performance. Re-evaluate on each real business's history before using the outputs for operational decisions.

## Optional models

The project includes Prophet and TensorFlow LSTM candidates in `ml_service/app/optional_models.py`. The standard Docker Compose startup now runs `ml-trainer`, which attempts to train the Gradient Boosting/category models, Prophet per-SKU candidates, and the LSTM before FastAPI becomes healthy. The bootstrap result is recorded in the shared model volume and exposed through `/health`; if an optional model is skipped, inspect logs and retry with `FRESHTRACK_FORCE_RETRAIN=1`. The included benchmark dataset is synthetic and must not be treated as evidence of real-world forecasting accuracy.

## How to train the default model

From the project root:

```bash
python -m ml_service.app.train --data ml_service/data/synthetic_daily_sales.csv --output-dir ml_service/artifacts --imputation knn
```

To retrain inside Docker against the shared ML artifacts volume:

```bash
docker compose exec ml-api python -m app.train --data /app/data/synthetic_daily_sales.csv --output-dir /app/artifacts --imputation knn
```

Alternative imputation choices: `--imputation mean` and `--imputation median`. Cleaned rows and provenance are written to `cleaned_daily_sales.csv` and `cleaning_report.json`; model comparison results are written to `model_metrics.json`; the trained model is `demand_model.joblib`.

## Try the end-to-end demo

After registering a workspace:

```bash
docker compose exec db psql -U freshtrack -d freshtrack -c "SELECT id, name, slug FROM accounts_organization;"
docker compose exec web python manage.py seed_demo_history --organization-slug YOUR_WORKSPACE_SLUG --days 365
docker compose exec web python manage.py run_forecasts --organization-slug YOUR_WORKSPACE_SLUG --horizon 14 --max-items 100
```

Then open `/analytics/` and inspect a generated run. Synthetic records and global model fallbacks are visibly labelled. Do not mix synthetic demo rows with real sales rows for the same item; FreshTrack rejects a mixed-source series for analysis.

## Automated scheduling

The Compose `scheduler` service runs the `schedule_forecasts` management command at 03:15 by default, using the Django `TIME_ZONE` (`Asia/Kolkata`). It runs the batch via `run_forecasts`, caps a batch at 100 items, and does not assume missing dates mean zero sales. Logs:

```bash
docker compose logs -f scheduler
```

A one-off batch is also available through `run_forecasts`. Do not enable `--assume-missing-zero` unless the source export is known to be complete for that date range.

## Important limitations and safety

- The default global artifact is trained on synthetic data for an immediately runnable demo. Store-specific forecasts should use a complete and recent sales history; the UI and API report fallback basis and warnings.
- A minimum 56-day consecutive daily history is required; 90–365+ days is preferred. Recent holdout metrics may be unstable with short or low-volume series.
- No unit conversion is performed. A historical sales unit that differs from the item's inventory unit is rejected.
- Purchase and waste records are collected and cleaned, but the default demand predictor currently uses sales lags and calendar features. Their history is retained for later feature engineering and waste-analysis improvements.
- The approximate forecast interval is based on absolute holdout residuals; it is not a probabilistic coverage guarantee.
- Waste score weights/thresholds are transparent heuristic rules and must be calibrated against real observed waste data before being presented as a business probability.
- Recommendations are decision support only and never trigger automatic purchasing.
- The FastAPI service uses a shared internal token for the local demo. Rotate secrets and harden all services before public deployment.
- Full Django/PostgreSQL end-to-end validation requires running Docker Compose in an environment with network access to pull the required images/packages.
