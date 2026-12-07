# FreshTrack Flutter PWA

Flutter Web client for the existing FreshTrack Django/PostgreSQL platform. This client uses the existing database and Django session authentication; it does not create a second data store.

## Requirements

- Flutter stable with Web support enabled
- The FreshTrack Django project and PostgreSQL services running
- A browser with cookies enabled

## Run locally

For local Flutter Web development on port `5000`, add these explicit origins to the backend `.env` file:

```env
CORS_ALLOWED_ORIGINS=http://localhost:5000
CSRF_TRUSTED_ORIGINS=http://localhost:5000
```

Start/rebuild the existing FreshTrack backend from the `freshtrack/` project root so the added `django-cors-headers` dependency is installed:

```bash
docker compose up --build -d
```

From this `freshtrack_flutter/` directory:

```bash
flutter pub get
flutter run -d chrome --web-port=5000 --dart-define=API_BASE_URL=http://localhost:8000
```

Open the URL printed by Flutter. Sign in using an existing FreshTrack account, or create a restaurant / NGO workspace from the registration links.

If your Django server runs on a different host or port, replace `API_BASE_URL` and add that exact Flutter origin to both Django allowlists. Do not use a wildcard CORS origin with credentialed session cookies.

## Build the installable PWA

```bash
flutter build web --release --dart-define=API_BASE_URL=https://your-freshtrack-domain.example
```

Deploy the contents of `build/web/` over HTTPS. For the simplest and most reliable Django session-cookie setup, serve the Flutter app and Django API on the **same origin** (for example, reverse-proxy `/api/` to Django). If you deploy them on separate origins, configure credentialed CORS, `CSRF_TRUSTED_ORIGINS`, secure cookie settings and HTTPS on the Django side. Do not disable CSRF protection.

## Implemented client modules

- Session login, logout and restaurant / NGO workspace registration
- Role-aware navigation and portal overview cards
- Inventory list, create, edit, stock adjustment and archive
- Expiry / low-stock alerts and inventory transaction history
- Surplus offers, NGO requests, withdrawal, restaurant acceptance, cancellation and completion
- Pickup proposals, rescheduling, confirmation, cancellation and event history
- NGO food requirements
- Purchase commitments and receiving / cancellation
- Historical activity records
- Forecast history and generation through Django's ML-service proxy
- Impact summary with the backend's calculation methodology
- Donation feedback submission / review list
- Workspace profile updates
- In-app notifications
- Superuser-only platform overview

## Important implementation and security notes

- Every tenant-specific API request is authorized and filtered by Django. Hiding a Flutter menu item is not an authorization control.
- The FastAPI ML service is never called directly by Flutter. Django keeps the ML service token private.
- Session cookies and CSRF tokens are used for state-changing requests.
- Private workspace data is not written to browser local storage or the service-worker cache.
- Do not treat an offline mutation as successful. The app requires a live backend for writes.
- Date/time fields in the initial forms accept ISO values. For example: `2026-11-19T10:30:00+05:30`.
- The first version provides a responsive workspace client. Some advanced web-only operations such as CSV bulk import/export, POS key management, feedback moderation and destructive organization administration remain in the Django web admin/portal.

## Backend API additions

`apps/inventory/flutter_api.py` provides the Flutter JSON endpoints. `config/urls.py` mounts them under `/api/v1/flutter/` and `/api/v1/auth/`. The existing portal summary and impact endpoints are reused.

Run backend checks and tests from the Django project root:

```bash
python manage.py check
python manage.py test apps.inventory
```

## Verification status

The archive has been statically inspected and the new Python modules pass Python syntax compilation. A Flutter SDK and Dart analyzer were not available in the build environment, so `flutter analyze`, `flutter test` and `flutter build web` must still be run on the machine with Flutter installed. Do not interpret source generation as proof of a successful runtime integration.
