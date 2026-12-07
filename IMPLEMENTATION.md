# FreshTrack — Weeks 5–6 implementation

This document maps the Weeks 5–6 project brief to the current implementation and records the operational boundaries of the MVP.

## 1. Delivered functionality

### Surplus listing portal

Restaurant users can publish a surplus offer from `/surplus/new/`. An offer is linked to a restaurant-owned inventory lot and records the offered quantity, item expiry (from the lot), pickup location, optional pickup-point coordinates, explicit availability start/end window and notes. If listing coordinates are omitted, the matcher falls back to the restaurant workspace coordinates. Active offers reserve stock so multiple listings cannot over-commit the same inventory. A completed handoff updates on-hand stock, writes an inventory transaction and creates a donation log.

### NGO requirements and recommendation engine

NGO users can maintain their organisation collection address and optional latitude/longitude at `/ngo/needs/`, then create, edit, pause or reactivate one or more food requirements. A requirement can include a food category and/or comma-separated keywords, a minimum and optional maximum quantity, a unit, a maximum search radius and a priority.

New offers require an explicit start and end time; legacy offers with a blank start are treated as immediately available and a blank end has no configured closing time. Pickup appointments must fit inside any published listing window and finish no later than the listed item's expiry date. The donor can enter exact pickup-point coordinates; otherwise the matcher falls back to the restaurant workspace coordinates.

The first release uses an explainable cold-start scoring model. It ranks open listings using:

- food/category/keyword compatibility: 45% of the score;
- quantity-range fit: 25%;
- donor proximity within the NGO's configured radius: 30%.

The matching engine presents a score and the reasons behind it. It does not auto-accept offers or automatically book vehicles. NGO users make the final request. If either workspace has no coordinates, the UI marks distance as unverified rather than claiming a measured distance. Unit mismatches are displayed as a warning and require users to verify the quantities.

**AI limitation:** this is a deterministic, explainable recommendation algorithm for the cold-start stage, not a learned ranking model. The system does not yet have a labelled dataset of accepted/rejected offers or successful pickup outcomes from which to train and validate a supervised recommender. Calling it a trained AI matching model would overstate the evidence. A later model can be trained from these logged outcomes while retaining the current rules as a safe baseline.

### Calendar-based pickup coordination

After a restaurant accepts an NGO request, either organisation can open `/pickups/` and propose a pickup time from the listing. The other organisation must confirm the proposal. A reschedule resets the appointment to `Awaiting confirmation`; either party can cancel an unfinished appointment. The calendar is workspace-scoped and shows upcoming proposals/confirmations plus recent completed/cancelled history. A schedule event records each proposal, reschedule, confirmation, cancellation and completion.

### Notifications

Marketplace and pickup transitions create in-app notifications for active users in the affected workspace. Email notifications use the configured Django email backend. Local development defaults to the console backend, so email text is printed in the web container logs rather than delivered to a real mailbox. Cloud delivery requires a real SMTP provider and credentials in `.env.cloud`.

### React dashboards

The restaurant dashboard React view (`/dashboard/`) presents inventory health, latest saved waste-risk assessments, open requests, upcoming pickups and completed donations. The NGO React view (`/ngo/`) presents ranked offers, food needs, upcoming pickups, pickup history, completed received donations and estimated beneficiary meal portions. Both dashboards fetch workspace-scoped JSON from `/api/v1/portal/...` endpoints.

The browser loads the React 18 UMD runtime from unpkg. An internet connection is required for the React enhancement to mount; the Django pages and server-rendered workflows remain available when the runtime cannot load.

### Sustainability impact dashboard

The platform impact report is available at `/impact/`. It aggregates completed handoffs for selectable periods (30, 90, 180 or 365 days) and reports:

- completed donations;
- food diverted converted from `kg` and `g` records;
- estimated meal portions;
- estimated kg CO2-equivalent;
- participating donor and recipient workspaces;
- month-by-month known-weight totals.

Default factors are configurable with `FRESHTRACK_MEAL_KG` (default `0.5 kg per estimated meal`) and `FRESHTRACK_CO2E_KG_PER_KG_FOOD` (default `2.5 kg CO2e per kg recovered food`). They are planning proxies, not audited lifecycle factors. Pieces, packs, boxes and volume units are excluded from the kg total until reliable item-specific weights/densities are available. Completed records are not proof that meals were served or that food avoided landfill; these totals must be labelled as estimates in presentations and external reporting.

## 2. Main routes

| Route | Purpose |
|---|---|
| `/surplus/` | Restaurant surplus offers and request status |
| `/surplus/new/` | Publish a surplus offer |
| `/ngo/` | NGO recommendations, requests, received donations and dashboard |
| `/ngo/needs/` | NGO collection profile and food requirements |
| `/ngo/needs/<id>/edit/` | Edit a saved NGO food requirement |
| `/workspace/profile/` | Restaurant pickup address and proximity coordinates |
| `/pickups/` | Shared pickup calendar and history |
| `/pickups/listing/<id>/` | Propose or reschedule a pickup slot |
| `/notifications/` | Current user's in-app notification inbox |
| `/impact/` | Aggregate sustainability report |
| `/api/v1/portal/business/` | Authenticated restaurant dashboard JSON |
| `/api/v1/portal/ngo/` | Authenticated NGO dashboard JSON |
| `/api/v1/portal/impact/` | Authenticated aggregate impact JSON |
| `/api/v1/portal/notifications/` | Authenticated current-user notification summary |
| `/healthz/` | Minimal unauthenticated web-container liveness endpoint |

## 3. Database changes

- `apps/accounts/migrations/0003_organization_location.py` adds organisation address, contact and optional geographic coordinates.
- `apps/inventory/migrations/0010_redistribution_coordination.py` adds NGO food requirements, pickup appointments, pickup event history and in-app notifications.
- `apps/inventory/migrations/0011_surplus_availability_window.py` adds explicit pickup availability windows and optional pickup-point coordinates to surplus offers.

Run `python manage.py migrate` (or the Compose migration command) before using the new pages.

## 4. Cloud deployment preparation

The repository includes `docker-compose.cloud.yml`, `Caddyfile`, `.env.cloud.example` and `CLOUD_DEPLOYMENT.md`. The cloud stack uses PostgreSQL persistent storage, a one-shot ML trainer, an internal-only FastAPI service, Django/Gunicorn, the scheduled forecasting process, WhiteNoise static files and Caddy-managed HTTPS. It is deployment-ready configuration, not a deployment that has already been run against a real cloud account/domain.

## 5. Known limitations to retain in the final report

1. Matching is rules-based and explainable; it is not yet trained from historical accept/decline or successful-pickup labels.
2. Location ranking depends on accurate coordinates supplied by the NGO and by the listing (or donor workspace fallback). Coordinates are optional; no geocoder is bundled.
3. Notifications are in-app plus optional email. SMS, WhatsApp and browser push are not implemented.
4. The pickup calendar coordinates appointments but does not optimise routes, assign drivers or integrate with a vehicle fleet.
5. Meal and CO2e figures are configurable estimates. Only kg/g donation units contribute to the food mass total by default.
6. React loads from a CDN, so the dashboard enhancement needs browser network access to that CDN.
7. The cloud Compose configuration must be configured with a real domain, strong secrets, SMTP values, DNS and open ports 80/443. It has not been deployed or security-audited in this environment.
