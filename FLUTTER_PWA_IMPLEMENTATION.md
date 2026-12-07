# Flutter PWA implementation notes

## Source of truth

- Django web application: `freshtrack/` in the Weeks 5–6 archive.
- Flutter client: `freshtrack_flutter/` from Phase 1, expanded in this implementation.
- PostgreSQL remains the only application database.

## API surface added

| Area | Endpoints |
|---|---|
| Authentication | `/api/v1/auth/csrf/`, `/login/`, `/register/<kind>/`, `/session/`, `/logout/` |
| Workspace | `/api/v1/flutter/workspace/` |
| Inventory | `/inventory/`, `/inventory/<id>/`, `/inventory/<id>/adjust/`, `/categories/`, `/transactions/`, `/alerts/` |
| Marketplace | `/marketplace/`, `/marketplace/new/`, `/marketplace/<id>/<action>/` |
| NGO needs | `/needs/`, `/needs/<id>/toggle/` |
| Pickups | `/pickups/`, `/pickups/listing/<id>/propose/`, `/pickups/<id>/<action>/` |
| Purchases | `/purchases/`, `/purchases/<id>/<action>/` |
| Feedback | `/feedback/` |
| Notifications | `/notifications/` |
| Historical data | `/historical/` |
| ML analytics | `/analytics/`, `/analytics/generate/` |
| Admin overview | `/admin/` |

All endpoints use the Django session and CSRF middleware. Workspace-specific endpoints perform server-side role and organization checks.

## Key workflow rules retained

- Restaurant inventory is tenant-scoped.
- NGO users cannot access restaurant inventory or analytics.
- Only a restaurant can publish a surplus offer.
- An NGO requests an available offer; the restaurant accepts it.
- The donor/recipient pair is fixed by the accepted offer.
- Pickup proposals must be future-dated and within the listing's availability and expiry window.
- Pickup slots conflict-check both participating organizations.
- The organization that proposed a pickup cannot confirm its own proposal.
- Donation completion requires an accepted offer and, if an appointment exists, a confirmed appointment.
- Donation completion deducts inventory and records an inventory transaction and donation log.
- Impact continues to use the existing completed-donation calculation and its stated meal / CO2e assumptions.

## Known gaps vs. complete web portal

The Flutter release covers the main daily operational flows. The following web-only administrative or bulk workflows remain available through the Django web portal and are not yet mirrored as Flutter screens: CSV inventory import/export, historical CSV import/export, POS integration key management, full feedback moderation, organization deletion, and advanced admin user/workspace controls. The admin Flutter page is an overview only.

## Verification

Static Python compilation passed for the added API module and URL configuration. Django runtime checks, automated test execution, Flutter analyzer, Flutter tests and web release build require the user's local environment and have not been claimed as passed.
