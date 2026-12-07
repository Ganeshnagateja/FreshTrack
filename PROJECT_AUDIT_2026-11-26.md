# FreshTrack source audit and implementation notes — 26 November 2026

## Source examined

This audit is based on the uploaded `freshtrack.zip` archive supplied on 26 November 2026. The archive contains the Django application, PostgreSQL configuration and migrations, FastAPI ML service, Docker Compose files, server-rendered Restaurant/NGO/Admin portals, and the Flutter web client.

## Existing implementation found

- Django session authentication, CSRF bootstrap and role-specific registration.
- Restaurant inventory CRUD, stock adjustments, category taxonomy, expiry/low-stock alerts, transactions, historical records and purchase commitments.
- Restaurant surplus listings and NGO request/withdraw workflows.
- NGO food requirements and a weighted matching service.
- Shared pickup proposal, confirmation, cancellation, rescheduling and event history APIs.
- Donation feedback submission and superuser moderation APIs.
- Impact aggregation and notifications.
- FastAPI forecasting, waste-risk and reorder endpoints, with Docker-managed ML artifacts and scheduler.
- Flutter role-aware Restaurant, NGO and Admin navigation with the APIs documented in `FLUTTER_API_AUDIT.md`.

## Changes made in this update

1. **Inventory/category forms:** Flutter now loads the category list and displays a real category dropdown instead of requiring users to guess and type a database ID. Forms that need an existing inventory item now load the restaurant's items into a selector rather than asking users to type an item ID.
2. **Category API errors:** inventory creation returns a clear message when a stale or invalid category ID is submitted.
3. **Forecast history API:** optional reverse one-to-one risk/reorder records are now handled when absent. Previously, accessing a missing reverse one-to-one relation could raise its model's `DoesNotExist` exception and fail the entire forecast-history request with HTTP 500.
4. **Forecast presentation:** forecast history now displays model/horizon details, available metrics, risk/reorder information and a demand line chart instead of a mostly blank generic record card.
5. **Pickup proposal UX:** the Flutter proposal form now uses date and time pickers, validates that the end is after the start, and sends ISO date-time values to Django.
6. **Admin Flutter workflows:** added organization listing and exact-name-confirmed workspace deletion, plus feedback publish/hide moderation actions using the existing superuser-only endpoints.
7. **Visual refresh:** added a more deliberate workspace page header and clearer visual hierarchy while retaining the existing FreshTrack role and API architecture.
8. **Regression tests added:** valid category creation, invalid category handling and forecast-history serialization when optional assessment records are absent.

## Remaining limitations

- Flutter still does not provide CSV inventory/history import/export.
- Flutter still does not provide POS integration-key management.
- Flutter Admin still does not provide full user account/role management.
- Pickup appointments are presented as an actionable schedule list; a month/week calendar grid is not yet implemented.
- Barcode scanning remains available in the existing web portal, not in the Flutter client.
- Forecast generation still requires sufficiently complete, recent historical sales data; it must not silently treat missing days as zero unless the user explicitly confirms that assumption.

## Verification performed in this environment

- Python `compileall` completed successfully for `apps`, `config` and `ml_service`.
- FastAPI/ML service tests passed: `PYTHONPATH=ml_service pytest -q ml_service/tests` — 18 passed.
- Django runtime tests could not be executed here because Django and the PostgreSQL driver are not installed in this environment.
- Flutter analyze, test and web release build could not be executed here because the Flutter/Dart SDK is not installed in this environment.
- Run the verification commands below on the Windows machine before replacing the currently working folder.

```cmd
cd freshtrack_flutter
flutter pub get
flutter analyze
flutter test
flutter build web --release --dart-define=API_BASE_URL=http://localhost:8000
```

For Django tests, run from the project root in the running Docker stack:

```cmd
docker compose -p freshtrack-signal-desk exec web python manage.py test apps.inventory.tests_flutter_api
```

Do not treat compilation as proof that runtime integration or deployment is fully verified.
