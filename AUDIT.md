# Weeks 3–4 feature audit — FreshTrack

## Requirement checklist

- [x] Historical sales, purchase/receipt, and waste event collection with organization-scoped records and CSV ingestion.
- [x] Data cleaning: date/SKU/target validation, duplicate product-date aggregation, consistent units, KNN/mean/median imputation for optional numeric covariates, row-level imputation flags, JSON audit report, and daily continuity checks.
- [x] Demand targets are never imputed. Invalid/missing/negative demand target rows are dropped; any affected missing calendar target stays unresolved and blocks training.
- [x] Product/category-aware daily training datasets and Gradient Boosting plus weekly seasonal-naive benchmark.
- [x] Prophet per-product candidates and global LSTM candidate training configured in normal Docker Compose bootstrap. Check `/health` and trainer logs for actual model status.
- [x] Daily demand forecast endpoint and Monday-start weekly summaries (weekly totals are aggregated from daily predictions).
- [x] Explainable, deterministic waste-risk score incorporating days to expiry, on-hand stock, and forecast demand. Missing expiry yields unassessable, not a fabricated score.
- [x] Smart reorder recommendation using forecast demand, lead time, review period, safety stock, and storage capacity.
- [x] FastAPI internal-token-protected endpoints for forecast, risk, reorder, and model metrics.
- [x] On-demand Django analysis, result persistence in PostgreSQL, daily batch scheduler, and UI provenance/warning labels.

## Important limits to disclose

1. The bundled training data and bundled metric values are synthetic demonstration assets. They demonstrate a runnable pipeline only; they do not prove operational accuracy.
2. Prophet/LSTM startup training is configured in Docker Compose but must be confirmed on the machine running Docker by checking `docker compose logs ml-trainer` (with the actual Compose project selector) and `GET /health`. Training may skip an optional model if the data or dependency is unsuitable; the status should be addressed rather than hidden.
3. The standard API forecasts daily demand and builds weekly totals by aggregation; it does not train a distinct weekly-target model.
4. Risk scores are transparent rule-based scores, not learned/calibrated probabilities of waste.
5. Incoming stock is tracked through restaurant purchase commitments. The estimate includes pending deliveries due inside the replenishment window, excludes overdue commitments, and still requires human review; it does not model supplier reliability or automatically create a purchase order.
6. When sales data are incomplete, do not check the “missing dates mean zero” option unless the source export is complete and absent dates really mean zero demand. Missing/invalid demand targets cannot be repaired with KNN/mean/median.

## Run verification

From `ml_service/`:

```bash
PYTHONPATH=. pytest -q
python -m app.train --output-dir artifacts --include-prophet --include-lstm
```

The full training command requires the packages in `requirements-models.txt`. Normal Compose startup invokes `app.ensure_trained` automatically, using the persistent `ml_model_store` volume and a versioned marker. To force a retrain after fixing a model issue, use `docker compose -p YOUR_PROJECT run --rm -e FRESHTRACK_FORCE_RETRAIN=1 ml-trainer`.

## UI changes in this update

- Unified public landing, role-login, registration and admin palette with the signed-in workspace (ink, cobalt, vermilion, citron, cool-paper surfaces).
- Replaced the unlabeled mobile hamburger glyph with an explicit **Menu / Close** control. It opens the nav drawer, updates accessible state, supports Escape/outside/backdrop/route close, and keeps workspace name visible on small screens.
- Added restrained view-enter and scroll-reveal transitions; all animations respect `prefers-reduced-motion`.
- Preserved horizontal desktop navigation and the mobile off-canvas pattern; public and authenticated navigation use consistent interaction labels.


## Additional quality and usability improvements in this update

- Expiry risk is now returned as `unknown / not assessable` when the available forecast does not cover every day through expiry; the detail page does not show a misleading low score.
- Analysis orchestration verifies that the prepared history reaches the current local date and that the returned forecast starts tomorrow and contains the complete requested future window. Missing daily targets are not silently turned into zeros without explicit operator confirmation.
- Risk reason codes and reorder warnings are mapped to plain-language explanations on the detail page; card and table layouts have responsive overflow protections.
- Restaurants can track expected inbound deliveries. Receipt updates on-hand stock, creates an inventory transaction and records a purchase event for the Historical Data Lab. Waste stock adjustments create historical waste observations.
- NGOs can provide post-completion ratings for food condition, taste/flavour, packaging and pickup experience. Reviews are tied to completed donations, limited to one per listing and held for superuser moderation. NGOs see published donor ratings on available offers; restaurants see their published feedback summaries.
- The admin console has a pending-feedback moderation queue. Review comments, private follow-up flags and moderation notes are not exposed as public donor-quality signals.
