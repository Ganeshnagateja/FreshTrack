# FreshTrack Flutter PWA — consolidated release notes

## Included in this client

The Flutter client is integrated with the Django API in this repository and provides role-aware navigation for restaurant, NGO and administrator accounts.

- Authentication: login, restaurant/NGO registration, current-session check, logout.
- Restaurant: overview, inventory CRUD/archive, stock adjustment, categories, expiry/stock alerts, surplus marketplace, pickup scheduling, purchase commitments, demand forecasts, historical records, impact, feedback review, workspace profile and notifications.
- NGO: overview, surplus offers and request/withdraw actions, pickup calendar, food needs, impact, feedback submission, workspace profile and notifications.
- Administrator: platform overview, impact and notifications.
- Shared API: Django session cookies, CSRF-protected writes, server-side organization scoping and Django-to-ML forecast proxy.

## Authentication hardening in this release

`ApiClient.ensureCsrf()` now fetches a fresh CSRF token before every POST/PATCH/DELETE operation. This avoids reusing a pre-login token after Django rotates the CSRF secret during authentication. Browser credentials remain enabled on the Dio browser adapter. The ML service token is not placed in Flutter.

## Known limitations — do not present these as implemented in Flutter

The backend's existing web portal still owns these workflows; this Flutter client does not yet provide equivalent screens/actions for them:

- CSV bulk inventory import/export and historical CSV import/export.
- POS integration-key management.
- Full feedback moderation queue/actions.
- Destructive organization deletion and advanced administrator user/workspace management.
- Full calendar grid visualization; pickup records and workflow actions are presented as a data list.

Use the Django web portal for those workflows.

## Build and run

From `freshtrack_flutter`:

```bash
flutter pub get
flutter analyze
flutter test
flutter build web --release --dart-define=API_BASE_URL=http://localhost:8000
```

Serve `build/web` on the same origin used in `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS`, e.g. `http://localhost:5000` for local testing. Django must be running at the configured API base URL.

## Verification status

The user has manually verified the following authentication flow against their running backend: CSRF bootstrap 200, login 200, authenticated session 200, business portal 200, logout 200, and post-logout session 401. This confirms that flow in the user's tested environment. It is not a substitute for running the complete Flutter analyzer/test/release-build commands on the target machine.
