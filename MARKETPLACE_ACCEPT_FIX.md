# Marketplace acceptance fix

## Problem

Accepting an NGO pickup request raised PostgreSQL's `NotSupportedError`:

`FOR UPDATE cannot be applied to the nullable side of an outer join`

The surplus listing query used `select_for_update()` together with `select_related("recipient_organization", ...)`. Since `recipient_organization` is nullable, Django emits an outer join. PostgreSQL cannot lock the nullable side of that join with an unrestricted `FOR UPDATE`.

## Fix

The marketplace listing lock now uses:

```python
SurplusListing.objects.select_for_update(of=("self",)).select_related(...)
```

This locks only the `SurplusListing` row. Related objects can still be fetched with `select_related`, and functions that need to mutate stock separately lock the `InventoryItem` row explicitly. This preserves transaction safety without attempting to lock the nullable joined row.

Applied to the NGO request, restaurant acceptance, and donation completion paths for consistent locking behavior.

## Test

`apps/inventory/tests_marketplace.py` already includes an end-to-end test that creates an offer, requests it from an NGO, accepts it as a restaurant, and completes the donation while verifying the stock deduction and transaction log. Run it against PostgreSQL to exercise this database-specific locking behavior:

```powershell
docker compose -p freshtrack-signal-desk exec web python manage.py test apps.inventory.tests_marketplace
```
