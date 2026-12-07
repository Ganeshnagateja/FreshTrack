# FreshTrack role access and public landing page

## Public entry point

- `/` is the public landing page. It describes the platform and links to each portal.
- `/accounts/login/` is a portal chooser.
- `/accounts/login/restaurant/` signs in restaurant / food-business users.
- `/accounts/login/ngo/` signs in NGO / community-kitchen users.
- `/admin/login/?next=/admin-console/` is the small Admin entry at the top of the landing page.
- `/accounts/register/restaurant/` and `/accounts/register/ngo/` create workspaces of the corresponding type.

## Role rules

- `Organization.kind` stores `restaurant` or `ngo`. Existing workspaces migrate to `restaurant` by default so existing users retain the current inventory portal.
- Public registration cannot create staff or superusers. Admin accounts must be provisioned through Django's `createsuperuser` command or another trusted operator workflow.
- Restaurant accounts can use inventory, expiry tracking, data lab, analytics, POS integrations and surplus-offer management. The `tenant_required` decorator redirects NGO accounts to the NGO portal.
- NGO accounts can browse available offers from restaurant workspaces, request pickups, withdraw a pending request, and view open/completed requests. They cannot access a restaurant's inventory or analytics. The `ngo_required` decorator redirects restaurant users to the restaurant dashboard.
- Only an active Django superuser can access `/admin-console/`. The standard Django Admin is also available at `/admin/` to Django staff accounts.

## Surplus exchange MVP

1. Restaurant selects an active item and publishes a quantity and pickup location. The quantity is checked against current stock and other active offers, but is not deducted yet.
2. NGOs see available, non-expired offers. Requesting an offer changes its status to `requested` and associates it with the NGO workspace.
3. Restaurant accepts or cancels the request.
4. On completion, the app locks the listing and item, verifies current stock and remaining reservations, reduces on-hand quantity, writes a `donated` `InventoryTransaction`, writes a `SurplusDonationLog`, and marks the listing completed.

This is a starter workflow, not a fully featured logistics marketplace: it does not yet implement identity verification, recipient approval, email/SMS notifications, pickup calendar integration, geospatial matching, or legal food-safety verification. Public NGO registration is role-separated but not document-verified.

## Destructive workspace deletion

`/admin-console/businesses/<id>/delete/` is POST-only, CSRF-protected, and requires the exact organization name as typed confirmation. It is restricted to active superusers. It deletes the workspace's historical records, stock transactions, expiry alerts, donation logs/listings, API keys, forecast runs and children, inventory items, and user accounts within a database transaction. Pending requests to a deleted NGO workspace are released back to the available pool. This operation is irreversible; production deployments should add a backup/soft-delete policy and audit the administrator performing deletion.
