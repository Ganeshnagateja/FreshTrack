# FreshTrack Signal Desk — architecture

## Scope

**Inventory and expiry foundation:** tenant/workspace signup, Django authentication, inventory create/edit/archive, stock adjustments and transaction audit, food categories, expiry-state calculation and email-digest command, CSV inventory import, browser barcode/QR scanner, and tenant-scoped POS REST endpoints.

**Weeks 3–4 predictive analytics:** event-level historical sales/purchase/waste collection and CSV ingestion, deterministic time-series preprocessing, optional numeric-feature imputation with provenance, a trained scikit-learn demand model and seasonal baseline, FastAPI model serving, on-demand expiry-risk/reorder analysis, persisted model outputs, and a daily scheduler for batch analysis.

**Weeks 5–6 redistribution and reporting:** tenant-scoped surplus offers with explicit pickup windows, NGO food-need profiles, explainable food/quantity/proximity ranking, two-party pickup appointments, audit events, in-app/optional-email notifications, React 18 role dashboards and aggregate sustainability reporting. A production-oriented cloud Compose/Caddy configuration is included, but deployment to a real cloud account/domain and Week 7–8 final hardening/testing have not been performed here.

## Main request paths

### Inventory request

```mermaid
flowchart TD
  Browser[Browser or POS server] --> URL[Django URL routing]
  URL --> Auth[Session login or X-API-Key authentication]
  Auth --> View[Inventory view or DRF viewset]
  View --> Scope[Workspace / organization scope]
  Scope --> Validation[Form / serializer / service validation]
  Validation --> DB[(PostgreSQL)]
  Validation --> Audit[Inventory transaction log]
  View --> Response[HTML or JSON response]
```

### Forecast request

```mermaid
flowchart TD
  User[Authenticated workspace user] --> Django[Django analytics view]
  Django --> History[Fetch sales history for one item and workspace]
  History --> Guard[Validate date coverage, units, freshness and gaps]
  Guard --> API[FastAPI internal service token]
  API --> Model[Item-local lagged Gradient Boosting vs weekly naive]
  Model --> Forecast[Daily forecast + holdout metrics]
  Forecast --> Risk[Expiry urgency + projected-surplus heuristic]
  Forecast --> Reorder[Lead/review window + safety stock + storage capacity]
  Risk --> Save[Persist results with source/model provenance]
  Reorder --> Save
  Save --> DB[(PostgreSQL)]
  Save --> UI[Forecast detail dashboard]
```


## Redistribution request path

```mermaid
flowchart TD
  Restaurant[Restaurant workspace] --> Offer[Publish surplus offer with expiry and collection window]
  Offer --> Needs[NGO food need profile]
  Needs --> Match[Explainable match score: food 45%, quantity 25%, distance 30%]
  Match --> Board[React NGO dashboard / donation board]
  Board --> Request[NGO requests offer]
  Request --> Donor[Restaurant accepts request]
  Donor --> Slot[Either party proposes pickup time]
  Slot --> Confirm[Counterparty confirms]
  Confirm --> Notify[In-app + optional email notices to both workspaces]
  Confirm --> Handoff[Donor records completed handoff]
  Handoff --> Stock[Inventory stock transaction + donation log]
  Handoff --> Impact[Aggregate impact dashboard]
  Handoff --> History[Pickup event history]
```

### Redistribution data and safeguards

- `SurplusListing` is attached to a restaurant-owned inventory lot. Quantity is reserved against other open offers, the listing inherits the item's expiry, and new listings require an explicit availability start/end. The offer can include exact pickup coordinates; otherwise the restaurant workspace coordinates are used. The request endpoint rechecks status, window, expiry and remaining stock before assigning the NGO recipient.
- `NGOFoodRequirement` belongs to an NGO workspace and stores food category/keywords, minimum/maximum quantity, unit, maximum radius and priority. The matcher uses an explainable weighted score: food compatibility 45%, quantity fit 25%, and great-circle distance 30%. It returns reasons and distance verification state; it does not auto-accept or auto-book.
- **Matching is a deterministic cold-start recommender, not a learned ranking model.** The project does not yet have enough real, labelled request/acceptance/pickup outcomes to train and validate a supervised matcher. The score should be evaluated and recalibrated against real platform outcomes before being described as a trained AI recommender.
- `PickupAppointment` is one-to-one with a listing. Either donor or recipient may propose/reschedule a slot after acceptance; the other organisation must confirm. Scheduling is checked against the offer window, expiry date, 60-day scheduling horizon and current appointment overlaps. `PickupScheduleEvent` records proposal, reschedule, confirmation, cancellation and completion.
- `PlatformNotification` creates user-scoped in-app messages for the affected workspaces. Email uses Django's configured backend; local mode prints to the web container console and cloud delivery needs SMTP configuration. SMS, WhatsApp and browser push are not included.
- `portal_api.py` exposes authenticated, organization-scoped business and NGO dashboard JSON, plus the platform-wide aggregate impact endpoint. The React 18 UMD runtime is loaded from unpkg; server-rendered Django workflows remain available as a fallback if the CDN does not load.
- The impact report counts completed handoffs only. It converts kg and g to kg, excludes other units without item-specific conversion data, and labels meal / CO2e equivalents as configurable estimates rather than verified meals served or audited avoided emissions.

## Expiry and waste-risk semantics

- **Expired:** expiry date precedes the current local date.
- **Expiring:** expiry is today or within the effective item/category alert window.
- **Fresh:** expiry is outside that alert window.
- **No date:** an expiry date is not recorded.
- **Depleted/discarded:** status is checked before active expiry logic.

The forecast-based waste-risk score is a 0–100 heuristic that combines expiry urgency and forecast demand before expiry. It is not trained to estimate a calibrated waste probability. A missing expiry date yields `assessable=false` and no score. If expiry occurs beyond the forecast horizon, the result declares the window limitation.

The reorder recommendation uses expected demand across lead time + review window, adds safety stock, subtracts current stock and pending purchase commitments due inside the demand window, and caps the new quantity by any configured storage capacity. Overdue commitments are excluded. No automatic purchase is placed.

## Data and provenance

### HistoricalRecord

Stores sales, purchase/receipt, and waste observations. Rows are scoped to an organization and linked to an inventory item. CSV/manual historical records do not mutate today's `InventoryItem.quantity`; real stock changes continue through the stock-adjustment workflow. When a restaurant confirms a purchase commitment receipt, the operation updates live stock and writes a separate historical purchase observation in the same transaction. Confirmed waste stock adjustments similarly write historical waste observations. The ambiguous `used / sell` adjustment is not automatically counted as a sale. The `demo` source marks generated historical records explicitly.

### PurchaseCommitment

Stores expected incoming deliveries per restaurant workspace and inventory item. A pending commitment is eligible for reorder calculations only when its expected delivery date is on/after today and no later than the analysis's lead-time + review window. When received, the view locks the commitment and inventory item, prevents over-capacity or expired-lot receipts, updates on-hand stock, records a stock transaction, and creates a historical purchase observation. Cancelled and overdue commitments do not reduce a reorder recommendation.

### DonationFeedback

Stores one NGO review per completed `SurplusListing`. The recipient NGO can rate food condition, taste/flavour, packaging, pickup coordination and overall experience, plus leave a comment and recommend the donor. Reviews are private pending moderation; only superusers can publish or hide them. Restaurant feedback pages and NGO offer cards aggregate published reviews only. The `needs_follow_up` flag and moderation notes remain administrator-only.

### Model data and artifacts

- `ml_service/data/synthetic_daily_sales.csv`: generated reproducible sample data for 12 SKUs / three years. All rows are labelled `synthetic_demo`.
- `ml_service/app/preprocessing.py`: validates dates/SKUs/targets, aggregates duplicates, imputes missing optional numeric fields using KNN/mean/median, emits `*_was_imputed` flags, and writes a cleaning report. Missing or invalid demand targets are dropped, never fabricated.
- `ml_service/artifacts/demand_model.joblib`: default scikit-learn model bundle.
- `ml_service/artifacts/model_metrics.json`: chronological 28-day recursive holdout comparison versus weekly seasonal-naive baseline.
- `ml_service/artifacts/cleaning_report.json` and `cleaned_daily_sales.csv`: preprocessing audit and output.

The global bundled model fallback is trained on synthetic demo data. It is only used if an item's history cannot support the item-local model; API responses, persisted metadata, and the detail page report that basis and warn not to treat it as a real operational forecast. Sufficient per-item history uses a local model fitted from the workspace's own series or the seasonal-naive baseline.

## Model evaluation

The bundled synthetic data evaluated at:

| Model / baseline | MAE | RMSE | WAPE | sMAPE |
|---|---:|---:|---:|---:|
| Lagged Gradient Boosting | 2.3546 | 3.3870 | 11.395% | 11.626% |
| Weekly seasonal naive | 3.1750 | 4.3290 | 15.365% | 15.698% |

These values only describe the generated dataset, not real-world performance. Real store records must be evaluated on their own chronological holdout.

## Services and scheduled jobs

- `web`: Django application and PostgreSQL schema migration at startup.
- `db`: PostgreSQL 16 persistent database.
- `ml-api`: FastAPI service (`/health`, `/v1/model-metrics`, `/v1/forecast`, `/v1/waste-risk`, `/v1/reorder-recommendation`). Internal routes require `X-Service-Token`.
- `scheduler`: separate Django management process that runs a batch at 03:15 Asia/Kolkata by default. It calls `run_forecasts`, caps the batch at 100 products, and skips inadequate/incomplete history. Review logs with `docker compose logs -f scheduler`.

## Tenant isolation

Authenticated users belong to one `Organization` in this MVP. Inventory/history access filters by organization. Django sends only the selected item's authorized sales series to the ML service, then stores results with the user's organization and item. Forecast details are filtered by organization ID. Synthetic/real sales records mixed for the same item are rejected to prevent provenance confusion.

This is application-level row scoping over shared PostgreSQL tables, not separate databases or PostgreSQL row-level security. Review authentication, authorization, secret storage, HTTPS, backups, and tenant-isolation tests before public deployment.

## References

See [`REFERENCES.md`](REFERENCES.md) for official Python, Django, PostgreSQL, scikit-learn, FastAPI, Prophet, TensorFlow, and dataset-reference documentation.


## Weeks 3–4 implementation audit

| Brief requirement | Current implementation | Status / caveat |
|---|---|---|
| Collect and preprocess sales, purchases, and waste into product/category time series | Tenant-scoped event records and CSV ingestion; daily preprocessing, duplicate aggregation, unit consistency checks, optional numeric KNN/mean/median imputation with flags, and continuity reports | Implemented. Demand targets are never imputed; missing dates are zero-filled only after explicit confirmation for complete exports. |
| Train Prophet and LSTM demand models for daily and weekly demand | Prophet per-SKU candidates and a global TensorFlow LSTM are trained by the Docker `ml-trainer` bootstrap; forecasts are daily and are aggregated to Monday-start weekly summaries | Training is wired into the normal Compose startup, but actual Prophet/LSTM success must be confirmed in `ml-trainer` logs and `/health`. Weekly totals are sums of daily forecasts, not independently trained weekly models. |
| Flag high waste risk from expiry, stock and demand forecast | FastAPI deterministic risk endpoint and persisted Django risk assessment with reason codes | Implemented as rule-based decision support, not a calibrated probability of waste. |
| Recommend reorder quantity based on forecast and storage capacity | FastAPI reorder calculation using forecast demand, lead time, review period, safety stock, pending purchase commitments and storage cap | Implemented. Incoming commitments are included only when due inside the demand window; no automatic purchase order is created. |
| FastAPI microservice, scheduled batch, and on-demand scoring | Protected FastAPI endpoints, Django on-demand analysis, PostgreSQL result persistence, daily scheduler | Implemented in code. Verify all four containers and the scheduler logs locally. |

### Data provenance and model-use limits

- Included training data and bundled baseline metrics are synthetic demonstration data. They prove that the pipeline runs; they do not prove accuracy for a real restaurant or NGO.
- `ml_service/app/ensure_trained.py` runs full model training once per artifact-bundle version. A model-training status marker lives in the shared `ml_model_store` volume. A failed/partial optional model is exposed through service health and should be retried explicitly after checking logs.
- Real business data must be imported and used for chronological validation/retraining before operational decisions rely on forecasts.
- Optional covariates such as purchase and waste quantities may be imputed for training with an audit flag. Missing, invalid, or negative sales targets are not imputed. The training command refuses unresolved calendar gaps unless an operator explicitly confirms that omitted rows in a complete export mean zero.
- Incoming purchase commitments are tracked separately from on-hand inventory. Reorder calculations use eligible pending commitments; the system does not yet model supplier reliability or partial deliveries.
