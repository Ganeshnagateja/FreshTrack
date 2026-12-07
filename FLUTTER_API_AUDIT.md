# FreshTrack Flutter API audit and Phase 2 implementation

The Flutter client now uses the Weeks 5–6 Django application as its source of truth.

## Backend API endpoints added

- Session auth: CSRF bootstrap, login, registration, current session and logout
- Workspace: read/update workspace details
- Inventory: tenant-scoped list/create/update/archive and stock adjustments
- Categories, transaction history and computed expiry/low-stock alerts
- Marketplace: list offers and request, withdraw, accept, cancel and complete actions
- NGO food requirements: list/create/toggle
- Pickups: calendar, propose/reschedule, confirm/cancel, event history and conflict checks
- Purchase commitments: list/create/receive/cancel
- Historical activity: list/create
- Feedback: NGO submit and workspace review list
- Notifications: list and mark read
- Analytics: forecast history and JSON forecast generation through the Django ML service proxy
- Admin: superuser-only platform overview

The APIs live in `apps/inventory/flutter_api.py` and are mounted in `config/urls.py`.

## Role and security controls

- All workspace APIs derive organization identity from the authenticated Django session.
- Restaurant-only inventory, analytics and purchasing APIs reject NGO users.
- NGO-only requirements and feedback submission reject restaurant users.
- Marketplace actions verify donor / recipient ownership and expected state transitions.
- Pickup actions verify organization participation; the proposing organization cannot confirm its own proposal.
- Forecast calls stay behind Django. The ML service token is not included in Flutter code.
- State-changing calls use CSRF protection and session cookies.

## Remaining web-only workflows

The Flutter client now includes organization listing/deletion (with exact-name confirmation) and feedback publish/hide moderation, using the existing superuser-only Django endpoints. CSV bulk inventory import/export, historical CSV import/export, POS integration-key management, full user account/role administration, barcode scanning and a full calendar grid remain in the Django web portal.

## Verification

Python source syntax compilation passed for the updated archive. Regression tests were added for inventory category selection/error handling and forecast-history serialization when optional one-to-one assessment rows are absent. Runtime Django tests and Flutter analyze/test/release-build still need to be run in an environment with the project's Python dependencies, PostgreSQL/Docker stack and Flutter SDK installed. The implementation is not represented as a verified zero-error production deployment until those checks pass.
