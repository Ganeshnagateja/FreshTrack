# FreshTrack — quality and role-feature update

This update extends the Milestone 2 project without changing its core Django/PostgreSQL + FastAPI architecture.

## Forecast-quality corrections

- A new analysis requires a contiguous, current sales series. The prepared history must reach the current local date, and the prediction service must return exactly the expected future dates in order. Stale, missing, or out-of-order forecasts are rejected rather than saved as current predictions.
- Waste risk is marked `unknown / not assessable` when no expiry date is available or the forecast does not cover the full period through expiry. The detail page displays the reason rather than a misleading low score.
- Risk reason codes and reorder warnings are translated to manager-readable explanations.
- Forecast detail panels support long values and warnings without horizontal overflow.
- Reorder calculations include eligible, pending purchase commitments due inside the replenishment window. Overdue commitments are excluded and explained.

## New Restaurant feature: incoming purchase commitments

Route: `/purchases/`

Restaurant users can record an expected delivery against an inventory item, including quantity, expected date, purchase reference, and note. A delivery can be cancelled or confirmed as physically received.

On receipt, the application locks the commitment and inventory item in a transaction, checks storage capacity and expiry constraints, updates the on-hand quantity, writes an inventory transaction, and adds a dated historical purchase observation. A cancelled commitment does not change stock.

Inventory items in this MVP represent an expiry-tracked lot as well as a product record. If a new delivery has a different expiry date, create a separate inventory record with its own SKU and expiry date before adding the commitment. A commitment is rejected when its expected arrival is after the selected lot's expiry date.

## New NGO feature: verified donation feedback

After a restaurant marks a handoff complete, the recipient NGO can submit one review for that specific listing. The form captures:

- Food condition at handoff (1–5)
- Taste/flavour when applicable (1–5)
- Packaging/handling (1–5)
- Pickup coordination (1–5)
- Overall donation experience (1–5)
- Would-recommend choice, optional comment, and a private administrator follow-up flag

Feedback starts in `pending` moderation. Only an active Django superuser can publish or hide a review. The restaurant sees published feedback in `/feedback/`; NGOs see the average published donor rating and review count on available offers and their own request/completion lists. Pending and hidden reviews never affect donor ratings. One review per completed listing is enforced by a one-to-one relationship and transaction-level duplicate check.

## Historical-data consistency

- Confirming an incoming purchase commitment adds a historical `purchase` observation as well as updating current stock.
- Manual stock receipt adds a historical `purchase` observation.
- Manual waste adjustment adds a historical `waste` observation.
- The ambiguous `used / sell` adjustment is deliberately not recorded as a sale: it may represent kitchen use or an internal movement. Import actual POS sales or create dated sale records in Data Lab.
- Synthetic demo history must remain separate from real workspace history. If an item combines demo and non-demo event sources, the forecasting service blocks analysis and explains the provenance conflict.

## Tests and verification

Automated Django regression tests have been added in `apps/inventory/tests_marketplace.py` for donation request/accept/complete, NGO feedback eligibility and uniqueness, rating moderation/visibility, purchase commitment receipt/cancellation/capacity/expiry checks, and stock-to-history consistency.

The ML service tests can be run from `ml_service/` with:

```bash
python -m pytest -q
```

The Django/PostgreSQL integration suite must be run with the project's dependencies and PostgreSQL available:

```bash
python manage.py check
python manage.py test apps.inventory.tests_marketplace
```

Static Python compilation, JavaScript syntax, CSS parsing, Compose YAML parsing, template URL-name checks, and the 18 ML service tests were checked while preparing this update. A live Django/PostgreSQL integration run was not available in the packaging environment.

## Scope limits

- Forecast models and risk/reorder logic remain decision-support features; they do not create purchase orders or guarantee food safety.
- The bundled training data and benchmark metrics are synthetic demonstrations. Real business data and chronological validation are required before operational use.
- Incoming stock does not currently model supplier reliability, partial receipts, or purchase-invoice reconciliation.
- Feedback moderation is a basic platform control, not a dispute-resolution or legal compliance workflow.
- NGO registration is role-separated but does not include document verification or manual organisation approval.
