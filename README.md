# FreshTrack — Inventory & Expiry Management

FreshTrack is a food inventory, expiry intelligence and surplus recovery platform. The public landing page directs users to role-specific Restaurant, NGO / community-kitchen, and administrator portals. The restaurant portal combines inventory, expiry tracking, historical data, forecasts, reorder guidance, integrations, and surplus offers; the NGO portal discovers surplus food offers and coordinates pickup requests; the superuser-only control console manages organisation workspaces and destructive administration.

## What is included

- A responsive operations dashboard with inventory, expiry, low-stock and activity summaries.
- Public product landing page with portal explanations and separate Restaurant, NGO / community-kitchen and small top-level Admin sign-in entry points.
- Role-specific registration and login. Restaurant and NGO accounts can only enter their matching portal; Django superusers use the Admin sign-in. Inventory and analytics remain workspace-scoped.
- A superuser-only platform control console showing workspace counts and a confirmation-protected workspace deletion action. Deleting a workspace removes its associated user accounts, stock, history, API keys, forecasts and surplus offers. Use this action carefully; it is permanent.
- A role-aware surplus exchange: restaurants publish quantity-limited offers with expiry inherited from the inventory lot, pickup address/optional coordinates, explicit start/end collection windows and handling notes. NGOs request offers; donors accept, cancel or complete a handoff. Completing a donation decrements stock and writes a donation transaction + donation log.
- An NGO needs profile with optional workspace coordinates, structured food/category/keyword requirements, quantity ranges, units, search radius and priority. The explainable matching engine ranks surplus by food fit (45%), quantity fit (25%) and proximity (30%) and exposes match reasons.
- A shared pickup calendar with donor/recipient proposals, counterpart confirmation, rescheduling, cancellation, pickup event history and in-app/email notifications.
- React 18 role dashboards for restaurant inventory health, risk distribution, donation tracking and upcoming pickups; NGO ranked matches, incoming requests, pickup history, received donations and beneficiary impact estimates.
- A sustainability impact dashboard with completed donation counts, known food weight diverted, estimated meal portions, estimated CO2e and month-by-month aggregation.
- Verified NGO donation-experience feedback: after a completed handoff, the recipient NGO can rate food condition, taste/flavour, packaging and pickup coordination (1–5), add a comment, recommend the donor, or privately request administrator follow-up. One review is allowed per completed listing; reviews require superuser moderation before they appear in restaurant feedback summaries or NGO donor-quality signals.
- Donor quality discovery: NGOs see each restaurant's average published overall rating and verified review count beside available offers. Pending or hidden feedback is not included.
- Incoming purchase commitments: restaurants can record expected deliveries, cancel them, or confirm physical receipt. Eligible pending commitments reduce future reorder suggestions; receiving a delivery updates stock and records a historical purchase event. Overdue commitments are excluded until confirmed, and an expired inventory lot cannot be reused for a new batch.
- Manual item creation/editing, categories, SKU/barcode fields, storage location, quantity/unit, reorder threshold, received date, expiry date and per-item alert override.
- Food category taxonomy with perishability profile, storage guidance, default alert window and indicative storage temperature.
- Expiry states: expired, expiring soon, fresh and no expiry date.
- Stock movement workflow for receiving stock, recording usage/sales and recording waste. Every successful change writes an audit transaction.
- CSV bulk import with a downloadable template, row-level validation report and partial-success behavior.
- Mobile-friendly barcode/QR scanner using `html5-qrcode`, with manual entry fallback.
- Workspace-scoped REST endpoints for POS integration. API keys are displayed once and stored as SHA-256 digests; they can be revoked.
- A scheduled `send_expiry_alerts` Django management command for daily email digests. Development defaults to console email.
- Django admin, database migrations, a demo-data command and focused tests.
- A keyboard-first Quick Find palette: press `Ctrl+K` (or `Cmd+K` on macOS) to jump between core pages.
- A Historical Data Lab for dated sales, purchase/receipt and waste observations, CSV ingestion, completeness indicators, and daily/weekly dataset exports.
- Production deployment configuration using Docker Compose, Gunicorn, WhiteNoise, PostgreSQL and Caddy-managed HTTPS; see [`CLOUD_DEPLOYMENT.md`](CLOUD_DEPLOYMENT.md).
- A FastAPI prediction microservice with a trained lagged Gradient Boosting model and weekly seasonal-naive baseline; per-item validation selects the stronger of the two for supported requests.
- Explainable expiry-linked waste-risk assessment, projected-surplus estimates, and storage-aware reorder suggestions (decision support only; no purchase orders are created).
- A trained, versioned model artifact; synthetic demo data covering 12 food SKUs across three years; dataset cleaning reports, KNN/mean/median imputation options and imputation provenance flags.
- A daily batch scheduler (default 03:15 Asia/Kolkata) plus a one-off `run_forecasts` management command. The scheduler skips items with insufficient or incomplete sales history instead of silently inventing zero-sales days.
- One consistent FreshTrack Signal Desk design system across the public landing page, Restaurant and NGO login/registration, admin console, and authenticated workspace: ink navy, cobalt, vermilion and citron accents with restrained motion and reduced-motion support.

## Stack

- Python 3.13 (Docker image; other supported Python versions can be used with compatible dependencies)
- Django 5.2 LTS
- Django REST Framework
- PostgreSQL 16 (Docker Compose)
- Psycopg 3 driver
- Server-rendered Django templates, custom responsive CSS and vanilla JavaScript
- `html5-qrcode` for browser-based camera scanning
- scikit-learn, pandas, NumPy and joblib for forecasting/preprocessing artifacts
- FastAPI + Uvicorn for the ML microservice
- Prophet and TensorFlow LSTM are included as Week 3–4 candidate models; Docker performs a one-time bootstrap attempt to train Prophet candidates and the LSTM before the prediction API becomes healthy. Their training status and validation reports are exposed in service health/model artifacts.

## Fastest setup — Docker Compose

Prerequisites: Docker Desktop / Docker Engine with Compose plugin.

1. Copy `.env.example` to `.env`. The file contains development-only settings.
2. From the project root run:

   ```bash
   docker compose up --build
   ```

   Compose starts PostgreSQL, runs the one-time `ml-trainer` bootstrap, applies Django migrations, starts the web application and FastAPI prediction service, and starts a separate scheduler that runs a batch every day at 03:15 in `Asia/Kolkata`. The prediction API waits for the trainer bootstrap to finish successfully. The scheduler skips items whose sales history is not adequate rather than filling gaps automatically.

3. Open <http://127.0.0.1:8000/> to explore the public landing page. Use the Restaurant or NGO portal card to create an organisation workspace at the matching registration link.
4. For platform administration, create a trusted superuser from the project folder:

   ```powershell
   docker compose exec web python manage.py createsuperuser
   ```

   Then use the small **Admin sign in** control at the top of the landing page. The platform control console is restricted to active Django superusers; do not grant staff/superuser flags to normal business or NGO accounts.
5. Add items manually, import the inventory CSV template, or load sample inventory with:

   ```bash
   docker compose exec web python manage.py seed_demo_inventory --username YOUR_USERNAME
   ```

6. Restaurant users land on <http://127.0.0.1:8000/dashboard/>. Open <http://127.0.0.1:8000/analytics/> for demand forecasting, waste-risk and reorder analysis, or <http://127.0.0.1:8010/docs> for the protected FastAPI API documentation. NGO users land on <http://127.0.0.1:8000/ngo/> for ranked surplus matches and pickup activity. Configure NGO food needs at `/ngo/needs/`, coordinate appointments at `/pickups/`, review notifications at `/notifications/`, and inspect network recovery totals at `/impact/`.

To stop the stack, press `Ctrl+C`, then run `docker compose down`. To reset the database **and remove saved data**, run `docker compose down -v`.

> The included Compose credentials, `DJANGO_SECRET_KEY` fallback, debug mode, and development server are for local development only. Do not expose this configuration to the public internet.

> **Role and deletion safeguards:** regular users must never receive `is_staff` or `is_superuser`. The public registration flow creates only Restaurant or NGO workspaces. Only an active superuser can open `/admin-console/` and permanently delete an organisation. This build does not yet verify NGO registration documents or require administrator approval, so public NGO registration is role-separated but not independently verified.

## Local Python setup (PostgreSQL must be running)

Prerequisites: Python 3.12+ recommended, PostgreSQL 16 or a compatible supported PostgreSQL release, and a database/user with permission to create tables. This project intentionally does not silently fall back to SQLite.

1. Create a PostgreSQL database and user. Example using `psql` as a PostgreSQL administrator:

   ```sql
   CREATE USER freshtrack WITH PASSWORD 'choose-a-local-password';
   CREATE DATABASE freshtrack OWNER freshtrack;
   ```

2. Create and activate a virtual environment on Windows PowerShell:

   ```powershell
   py -3.13 -m venv .venv
   .venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

3. Edit `.env` and set `DATABASE_URL` to your local PostgreSQL credentials, e.g. `postgresql://freshtrack:choose-a-local-password@localhost:5432/freshtrack`.

4. Run migrations and start the server:

   ```powershell
   python manage.py migrate
   python manage.py check
   python manage.py runserver
   ```

5. Register through <http://127.0.0.1:8000/accounts/register/>.

## Main routes

| Route | Purpose |
|---|---|
| `/` | Public landing page and role selection |
| `/dashboard/` | Restaurant inventory health dashboard |
| `/ngo/` | NGO React dashboard, ranked matches, pickup requests and received donations |
| `/ngo/needs/` | NGO food requirements and workspace pickup location |
| `/ngo/needs/<id>/edit/` | Edit a saved NGO food requirement |
| `/workspace/profile/` | Restaurant pickup address and geographic coordinates |
| `/pickups/` | Shared pickup calendar, confirmation and recent history |
| `/pickups/listing/<id>/` | Propose or reschedule a pickup time |
| `/notifications/` | Current user's notification inbox |
| `/impact/` | Aggregate food recovery and sustainability estimates |
| `/healthz/` | Web-container liveness endpoint |
| `/surplus/` | Restaurant surplus offers and request workflow |
| `/surplus/new/` | Publish a surplus food offer |
| `/feedback/` | Restaurant view of moderated NGO donation feedback |
| `/purchases/` | Restaurant incoming purchase commitments and receipt confirmation |
| `/ngo/donations/<id>/feedback/` | NGO feedback form for a completed donation |
| `/admin-console/` | Superuser-only workspace management, feedback moderation and destructive deletion |
| `/admin-console/feedback/<id>/moderate/` | Superuser-only publish/hide action for a donation review (POST) |
| `/api/v1/portal/business/` | Authenticated restaurant dashboard JSON |
| `/api/v1/portal/ngo/` | Authenticated NGO dashboard JSON |
| `/api/v1/portal/impact/` | Authenticated aggregate impact JSON |
| `/accounts/login/` | Choose the correct login portal |
| `/accounts/login/restaurant/` | Restaurant / food-business login |
| `/accounts/login/ngo/` | NGO / community-kitchen login |
| `/accounts/register/restaurant/` | Create a restaurant workspace |
| `/accounts/register/ngo/` | Create an NGO workspace |
| `/inventory/` | Searchable inventory with category, stock and expiry filters |
| `/inventory/new/` | Add item manually |
| `/inventory/import/` | CSV import and validation report |
| `/inventory/template.csv` | Download CSV template |
| `/inventory/<id>/edit/` | Edit item details |
| `/inventory/<id>/adjust/` | Receive/use/waste stock movement |
| `/alerts/` | Expiry watchlist and digest history |
| `/data-lab/` | Historical record summary and dataset preview |
| `/data-lab/records/new/` | Enter a dated sale, purchase or waste event |
| `/data-lab/import/` | Import historical activity CSV |
| `/data-lab/template.csv` | Download the historical activity CSV template |
| `/data-lab/dataset.csv` | Download daily or weekly aggregated dataset CSV |
| `/analytics/` | Forecasting, model health, historical coverage and saved analysis runs |
| `/analytics/generate/` | Generate a per-item demand/risk/reorder analysis (POST) |
| `/analytics/runs/<id>/` | View persisted forecast, validation metrics, risk factors and reorder details |
| `/categories/` | Food taxonomy and storage guidance |
| `/activity/` | Stock movement history |
| `/integrations/` | Create/revoke POS integration API keys |
| `/admin/` | Django administration site (staff accounts only) |
| `/api/v1/inventory/` | Inventory REST collection endpoint |
| `/api/v1/inventory/<id>/` | Single-item REST endpoint |
| `/api/v1/categories/` | Read-only food category endpoint |

## Historical data and predictive analytics

The Data Lab supports collection and preprocessing of dated sales, purchase/receipt, and waste observations. The forecasting layer consumes per-item daily sales histories and exposes predictions through a separate FastAPI service. Current live analysis is generated from a product's own recorded sales history whenever enough consecutive daily observations exist; the service never silently treats missing days as zero.

- **Historical records:** store dated sales, purchase/receipt, and waste observations linked to an inventory item and its workspace.
- **Manual entry:** add one observed event in `/data-lab/records/new/`.
- **Historical CSV import:** upload an event-level CSV at `/data-lab/import/`; the file is validated row by row and successful rows are retained even when other rows fail.
- **Data Lab:** `/data-lab/` shows record counts, basic completeness metrics, recent observations, and a daily/weekly dataset preview.
- **Dataset CSV export:** choose dates and daily/weekly aggregation, preview the resulting rows, then download the complete filtered dataset.
- **Admin:** historical records can also be inspected through Django Admin.

Historical records do **not** change current inventory quantity. Keep using the stock-adjustment flow for live on-hand stock changes. This separation is intentional: current quantity is a snapshot, while dated historical records are inputs for later demand analysis.

### Historical activity CSV columns

The downloaded template contains these columns:

```csv
record_type,record_date,sku,item_id,quantity,unit,reference,unit_price,waste_reason,source,notes
```

`record_type`, `record_date`, `quantity`, and `unit` are required. Include `sku` or `item_id` to identify an item within the signed-in workspace. Accepted record types are `sale`, `purchase`, and `waste` (the importer also accepts `sales`, `purchases`, and `receipt`/`receipts`). Dates use `YYYY-MM-DD`; `quantity` must be greater than zero and use the product's configured unit. The foundation does not convert between units. `unit_price` is optional and means the per-unit sale price or purchase cost, not the whole line value. `reference`, if supplied, must be unique for that workspace and record type; it should identify one line/event rather than an entire multi-item receipt.

Example rows (replace `TOM-001` with an SKU already in your workspace, or set `item_id` to that workspace's inventory ID):

```csv
record_type,record_date,sku,item_id,quantity,unit,reference,unit_price,waste_reason,source,notes
sale,2026-10-20,TOM-001,,12,kg,POS-LINE-1001,30.00,,pos,Example sales line
purchase,2026-10-20,TOM-001,,20,kg,PO-LINE-2101,18.00,,,Example stock receipt
waste,2026-10-21,TOM-001,,1.5,kg,WASTE-LINE-4101,,spoilage,csv,Example waste entry
```


### Deterministic dataset builder

The builder groups recorded events by product and date. It calculates daily sales, purchase and waste quantities, optional recorded sales/purchase values, event counts, and the number of days that contain observed records. Weekly output groups those rows by Monday-start calendar weeks. Dataset rows are sorted consistently and can be downloaded as CSV.

The optional **Fill missing dates with zero activity** choice inserts zero-activity rows only between a product's first and last recorded date within the selected window. Use it only when the source export is known to be complete for that period; an absent record might otherwise mean incomplete data, not zero sales. The output marks these rows in `zero_filled_days`. It does not fill dates before the first observation or after the last one.

The data quality panel highlights records without references and sale/purchase records without unit price. Missing prices do not prevent quantity-based aggregation, but their value totals are partial and should be interpreted accordingly. Each historical record's item must belong to the same organization, and records from different organizations are kept separate.

### Demand forecasting, risk scoring and reorder suggestions

- **Default deployed model:** a scikit-learn `HistGradientBoostingRegressor` trained on lag and calendar features. Its global artifact is trained on the bundled synthetic demo dataset for an immediately runnable demo; when per-item history is sufficient, the service fits and validation-tests a local model from that item's supplied series. A weekly seasonal-naive model is retained as a baseline and may be selected when its recent holdout error is lower.
- **Forecast horizon:** 7, 14, or 28 days in the UI; API-level limits are 1–28 days. The service returns daily predictions and Monday-start weekly totals aggregated from those daily outputs (partial weeks identify their `days_covered`; they are not independently trained weekly models). Historical data must have at least 56 consecutive daily observations and must be recent. A longer 90–365+ days is recommended.
- **Risk score:** an interpretable rule-based score on a 0–100 scale combining expiry urgency and expected surplus before expiry. It is not a calibrated probability of waste. Missing expiry dates result in an unassessable result, not a fabricated score.
- **Reorder recommendation:** forecast demand over the lead-time plus review window, adjusted for safety stock and eligible incoming stock commitments, then capped by configured storage capacity. Only pending commitments due inside the replenishment window are counted; overdue commitments are excluded. No automatic purchasing occurs.
- **Persistence:** Django stores forecast runs, daily forecast points, validation metrics, risk assessments, reorder suggestions, input-data provenance, and fallback warnings in PostgreSQL.
- **FastAPI:** `/health`, `/v1/model-metrics`, `/v1/forecast`, `/v1/waste-risk`, and `/v1/reorder-recommendation`. Protected endpoints require `X-Service-Token`; the default token is development-only.
- **Batching:** `run_forecasts` creates saved analyses for eligible items. The Compose `scheduler` container invokes it daily at 03:15 IST. Run `docker compose logs -f scheduler` to inspect batch outcomes. Use the one-off command below to test a batch manually.

### Dataset cleaning, provenance and model evaluation

The bundled dataset at `ml_service/data/synthetic_daily_sales.csv` was generated by this project; it is **not** a Kaggle dataset or real store history. It contains 13,140 daily rows, 12 food SKUs, and a three-year date range. Every row is marked `synthetic_demo`. It is designed to make the project runnable and the training/evaluation process reproducible, not to prove real-world business accuracy. The bundled dataset is intentionally complete and has no null cells, so no imputation was required for the reported training run; separate tests inject missing and negative optional values to verify KNN imputation and audit flags.

The default cleaning strategy is KNN imputation for missing or invalid optional numeric covariates (`purchase_quantity`, `waste_quantity`, `unit_price`, `on_hand_stock`, and `storage_capacity`) after standardizing their scales; physically invalid negative values are treated as missing. Mean and median imputation are available by flag. A SKU with mixed units is rejected rather than silently summed. Imputed cells are recorded with `*_was_imputed` flags, and the pipeline writes `cleaning_report.json` plus a complete `cleaned_daily_sales.csv`. If an entire optional column is missing, it is set to a documented placeholder value and flagged in the report; it must not be interpreted as observed truth. Missing/invalid/negative `sales_quantity` targets are dropped and counted, never imputed, because fabricating demand labels would bias evaluation.

A chronological 28-day recursive holdout on the synthetic data gave these results when the bundled artifact was trained:

| Model / baseline | MAE | RMSE | WAPE | sMAPE |
|---|---:|---:|---:|---:|
| Lagged Gradient Boosting | 2.3546 | 3.3870 | 11.395% | 11.626% |
| Weekly seasonal-naive baseline | 3.1750 | 4.3290 | 15.365% | 15.698% |

These values are only on generated demo data. Real-store performance must be measured on a chronological holdout made from that store's own records before operational reliance.

Train/retrain the default model from the project root:

```bash
python -m ml_service.app.train --data ml_service/data/synthetic_daily_sales.csv --output-dir ml_service/artifacts --imputation knn
```

Alternative cleaning strategies are `--imputation mean` or `--imputation median`. After training locally, restart the ML container or copy the updated artifacts into its configured artifact volume. To retrain directly inside the container, use the `/app/artifacts` volume:

```bash
docker compose exec ml-api python -m app.train --data /app/data/synthetic_daily_sales.csv --output-dir /app/artifacts --imputation knn
```

### Safely seed and try synthetic item history

After registering a workspace, find its ID/slug in Django Admin or with:

```bash
docker compose exec db psql -U freshtrack -d freshtrack -c "SELECT id, name, slug FROM accounts_organization;"
```

Then add clearly labelled synthetic demo items and dated sales/purchase/waste records to that one local development workspace (never run this against production data). The command refuses to attach synthetic history to a pre-existing non-demo item with the same SKU:

```bash
docker compose exec web python manage.py seed_demo_history --organization-slug YOUR_WORKSPACE_SLUG --days 365
```

Open `/analytics/`, select one of the `(... Demo)` products, and generate an analysis. The run detail explicitly labels the data as synthetic. A model fallback trained from synthetic global data is also labelled and warned about; don't treat either as an operational forecast.

To manually generate saved analyses for eligible inventory items:

```bash
docker compose exec web python manage.py run_forecasts --organization-slug YOUR_WORKSPACE_SLUG --horizon 14 --max-items 100
```

The default scheduler uses a 14-day horizon, at most 100 items per run, and does not assume missing dates equal zero sales. Its schedule can be changed by invoking `schedule_forecasts` with `--hour` and `--minute` (Django `Asia/Kolkata` time). Stop/restart the Compose stack to change the command arguments in `docker-compose.yml`.

### Optional additional model candidates

`ml_service/requirements-models.txt` includes Prophet and TensorFlow dependencies. On initial Compose startup, `ml-trainer` runs `python -m app.ensure_trained` to train the Gradient Boosting/category bundles, Prophet candidates, and the global LSTM before FastAPI becomes healthy. A marker in the persistent model volume prevents repeating this work on every restart. If the marker records a partial result, inspect trainer logs and model health; to retry after correcting an issue, run `docker compose -p YOUR_PROJECT run --rm -e FRESHTRACK_FORCE_RETRAIN=1 ml-trainer`. The model API and dashboard expose optional model availability and training status. Benchmark results bundled with the source are from synthetic data only; run fresh, chronological validation on genuine store data before using forecasts for operations.

## POS REST API

Create an API key in **POS integrations**. Pass the raw key in the `X-API-Key` header from a trusted server:

```bash
curl http://127.0.0.1:8000/api/v1/inventory/ \
  -H "X-API-Key: YOUR_FRESHTRACK_API_KEY"
```

Create an inventory item:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/inventory/ \
  -H "X-API-Key: YOUR_FRESHTRACK_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Tomatoes",
    "category": 1,
    "quantity": "6.000",
    "unit": "kg",
    "reorder_level": "2.000",
    "received_date": "2026-10-11",
    "expiry_date": "2026-12-31",
    "sku": "POS-TOM-01",
    "barcode": "890100000001"
  }'
```

The category ID must exist in `/api/v1/categories/`. For production, use HTTPS and keep API keys in a server-side secrets manager. Do not call write endpoints with an API key embedded in frontend JavaScript.

## Expiry emails

The dashboard and `/alerts/` calculate expiry states on each request. To send a daily digest, configure SMTP environment variables (see Django's email documentation) and schedule this command once per day:

```bash
python manage.py send_expiry_alerts
```

In Docker Compose, run it with `docker compose exec web python manage.py send_expiry_alerts`. The default email backend prints messages to the web process terminal, which is useful in development. Configure a real email backend before expecting delivery. A successful digest run logs each included item once per date and alert type, so repeated runs the same day do not re-send the same alert.

For Windows, schedule the command with Task Scheduler using the project's virtual-environment Python and working directory. For Linux, cron or the deployment platform's scheduler can run the same command.

## CSV format

Required columns:

- `name`
- `category` (must match a seeded category name)
- `quantity`

Optional columns:

- `unit` (`kg`, `g`, `L`, `ml`, `pcs`, `box`, `pack`)
- `expiry_date`, `received_date` (`YYYY-MM-DD`)
- `sku`, `barcode`, `reorder_level`, `storage_location`, `alert_days`, `notes`

SKU and barcode values must be unique within the workspace if supplied. Each valid row is committed individually; invalid rows are shown in the report and do not roll back valid rows. Import is limited to UTF-8 CSV files up to 5 MB.

## Data isolation and implementation notes

- All web inventory queries and API inventory querysets scope records to the authenticated workspace.
- Database uniqueness constraints prevent duplicate non-empty SKU/barcode values within a workspace while allowing reuse across different workspaces.
- Item archive is a soft archive: the item is marked discarded and its stock history remains available. Archived records are not included in the default inventory list.
- Expiry date and storage notes are operational helpers. Food labels, local food-safety rules, and professionally approved procedures take precedence over generic category guidance.
- The barcode UI scans codes into the field; it does not magically identify products or confirm item data. Camera support requires a supported browser and usually localhost or HTTPS.
- This is a project MVP, not a security-audited, production-hardened SaaS. Before deployment, configure secrets, HTTPS, secure cookies, backups, monitoring, proper email delivery, and a production server; review tenant permissions and integration policies.

## Quality checks

```bash
python manage.py check
python manage.py test
```

Marketplace and role workflow regression tests are in `apps/inventory/tests_marketplace.py`. They cover NGO donation feedback, superuser moderation, donor-rating visibility, incoming purchase commitments, receipt/waste history, matching scores and reasons, pickup proposal/confirmation/completion notifications, and the PostgreSQL row-locking paths. The ML pipeline has its own focused tests. Install the ML development requirements in a Python environment and run from the project root:

```bash
python -m pip install -r ml_service/requirements-dev.txt
PYTHONPATH=ml_service pytest -q ml_service/tests
```

The included tests cover KNN cleaning/provenance, demand target handling, forecast output constraints, service-token protection, missing-date rejection, risk-score bounds, and storage-capacity limits. Django/PostgreSQL integration tests still require a running PostgreSQL instance.

## References

The detailed reference list, including official framework docs and the browser scanning library, is in [`REFERENCES.md`](REFERENCES.md).

Weeks 5–6 redistribution features are documented in [`WEEKS5-6-IMPLEMENTATION.md`](WEEKS5-6-IMPLEMENTATION.md): NGO requirement profiles, explainable food/quantity/proximity ranking, shared pickup scheduling and confirmation, workspace notifications, React role dashboards and platform impact reporting. The matching engine is intentionally a deterministic cold-start recommender (not a trained ML ranker yet); see its methodology and limitations in that document. See [`ARCHITECTURE.md`](ARCHITECTURE.md) for request flow and data relationships, and [`CLOUD_DEPLOYMENT.md`](CLOUD_DEPLOYMENT.md) for the production Compose setup.


## Incoming stock and donation feedback

Restaurant users can open `/purchases/` to record expected supplier deliveries. Each commitment is workspace-scoped and references an inventory item, quantity in that item's unit, expected date, and optional purchase-order reference. A pending delivery whose expected date falls inside an analysis's lead-time + review window is passed to FastAPI as `incoming_stock` and subtracted from the suggested order. Overdue commitments are not assumed to arrive. Confirming receipt locks the commitment and item, checks storage capacity and expiry-lot validity, updates on-hand quantity, writes an inventory transaction, and adds a dated `HistoricalRecord` purchase observation. Cancelling a commitment does not alter current stock.

NGO users can rate only donations whose listing status is `completed` and whose recipient organization is their own. The one-to-one review records food condition, taste/flavour, packaging, pickup coordination, overall rating, recommendation intent, optional comment, and a private follow-up flag. Reviews begin in `pending` moderation. Only an active Django superuser can publish or hide them in `/admin-console/`. Restaurant feedback summaries and NGO offer-card donor ratings include published reviews only. One feedback record per completed listing is enforced by a database one-to-one constraint.

The earlier purchase/feedback schema changes are in inventory migrations `0008_purchase_commitments_and_donation_feedback.py` and `0009_donation_feedback_taste_rating.py`. Weeks 5–6 location and coordination schema changes are in accounts migration `0003_organization_location.py` and inventory migrations `0010_redistribution_coordination.py` and `0011_surplus_availability_window.py`.


### Donation feedback form startup fix

The donation feedback rating choices are defined at module scope in `apps/inventory/forms.py` so the nested `DonationFeedbackForm.Meta` class can resolve them during Django startup. A regression test verifies that all five rating fields expose the same 1–5 choices. No database migration is required for this fix.
