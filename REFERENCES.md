# References and attribution

FreshTrack's application-specific models, views, HTML templates, CSS, import workflows, tenant scoping, audit records, and API-key flow were authored for this project. The references below are official documentation or upstream library documentation used to verify framework and browser/library behavior; they are not copied application source.

## Project requirements source

- User-provided project brief: **AI-Powered Food Waste Management Platform for Surplus Identification and Redistribution Optimization**. The original brief covers inventory manual entry, CSV import, POS REST API readiness, expiry alert windows, food taxonomy/storage guidance, barcode/QR scanning, tenant-scoped records, Weeks 3–4 historical-data preparation and prediction, and the later NGO redistribution marketplace. This project implements the inventory and historical-data foundation, a FastAPI forecasting service with Gradient Boosting/seasonal baseline and a Docker bootstrap attempt for Prophet/LSTM, plus Restaurant/NGO surplus request workflows. See WEEKS3-4-AUDIT.md for exact scope, verification and limitations.

## Framework and database

- Django documentation: https://docs.djangoproject.com/en/5.2/
- Django tutorial / models: https://docs.djangoproject.com/en/5.2/intro/tutorial02/
- Django authentication: https://docs.djangoproject.com/en/5.2/topics/auth/
- Django management commands: https://docs.djangoproject.com/en/5.2/howto/custom-management-commands/
- Django email sending: https://docs.djangoproject.com/en/5.2/topics/email/
- Django deployment checklist: https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/
- Django REST Framework documentation: https://www.django-rest-framework.org/
- DRF quickstart: https://www.django-rest-framework.org/tutorial/quickstart/
- DRF serializers: https://www.django-rest-framework.org/api-guide/serializers/
- DRF viewsets: https://www.django-rest-framework.org/api-guide/viewsets/
- PostgreSQL documentation: https://www.postgresql.org/docs/current/
- Psycopg 3 documentation: https://www.psycopg.org/psycopg3/docs/
- FSSAI food-safety guidance (storage, expiry-label checks and stock rotation): https://www.fssai.gov.in/upload/knowledge_hub/1703415b34b13318ad0Bhog%20Manual.pdf

## Barcode / QR scanning

- html5-qrcode upstream project and usage docs: https://github.com/mebjas/html5-qrcode
- MDN Barcode Detection API support and secure-context caveats: https://developer.mozilla.org/en-US/docs/Web/API/Barcode_Detection_API

The UI uses Google Fonts (DM Sans and Manrope) when a network connection is available. The camera scanner library is loaded from the jsDelivr-compatible unpkg CDN URL in `templates/inventory/item_form.html`; for a locked-down/offline deployment, self-host the approved library asset and update that script URL. Browser camera access typically requires localhost or HTTPS.

## Design notes

- The landing page, role-specific authentication, admin console, responsive horizontal workspace navigation, inventory tables and analytics components are original FreshTrack UI code.
- The public landing and authenticated workspace share the Signal Desk ink/cobalt/vermilion/citron visual system. The mobile navigation uses an explicit Menu/Close label, keyboard/outside-close behavior and reduced-motion-aware animation.
- The project includes a Restaurant surplus-offer and NGO request/pickup workflow, alongside inventory, historical data preparation, and predictive analytics.

## UI typography

- Google Fonts (DM Sans, Space Grotesk and IBM Plex Mono): https://fonts.google.com/


## Historical data foundation references

- Django model fields, constraints and indexes: https://docs.djangoproject.com/en/5.2/topics/db/models/
- Django transactions and atomic record writes: https://docs.djangoproject.com/en/5.2/topics/db/transactions/
- Django file uploads: https://docs.djangoproject.com/en/5.2/topics/http/file-uploads/
- Python CSV module used for import/export: https://docs.python.org/3/library/csv.html
- Python date handling: https://docs.python.org/3/library/datetime.html

The historical importer and dataset aggregation in this step are deterministic application code; they do not use an AI model or imply that forecasts have been trained.

## Weeks 3–4 forecasting, cleaning and ML service

- scikit-learn `HistGradientBoostingRegressor`: https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html
- scikit-learn `KNNImputer`: https://scikit-learn.org/stable/modules/generated/sklearn.impute.KNNImputer.html
- scikit-learn `SimpleImputer` (mean/median options): https://scikit-learn.org/stable/modules/generated/sklearn.impute.SimpleImputer.html
- scikit-learn mean absolute error: https://scikit-learn.org/stable/modules/generated/sklearn.metrics.mean_absolute_error.html
- FastAPI documentation: https://fastapi.tiangolo.com/
- FastAPI request bodies and Pydantic validation: https://fastapi.tiangolo.com/tutorial/body/
- Prophet quick start: https://facebook.github.io/prophet/docs/quick_start.html
- TensorFlow time-series tutorial (optional candidate): https://www.tensorflow.org/tutorials/structured_data/time_series
- Kaggle M5 Forecasting Accuracy dataset (external option for experiments; not used for the bundled trained artifact): https://www.kaggle.com/competitions/m5-forecasting-accuracy/data

The bundled training dataset is generated by `ml_service/app/generate_demo_data.py`; it is labelled synthetic demo data, not copied from Kaggle or a real retailer. The normal Docker Compose startup invokes `ml-trainer` to train the scikit-learn global/category models, Prophet per-product candidates, and a global TensorFlow LSTM candidate before the prediction API becomes healthy. The actual outcome can be `trained` or `skipped` for each candidate; check `docker compose logs ml-trainer`, `GET /health`, and `ml_service/artifacts/model_metrics.json` after startup. Bundled metrics are only synthetic-data demonstrations; validate with real workspace history before operational decisions.


## Incoming stock, transactions and verified feedback

- Django transactions and row locking: https://docs.djangoproject.com/en/5.2/topics/db/transactions/
- Django aggregation (`Avg`, `Count`, `Sum`) for published donor-rating summaries: https://docs.djangoproject.com/en/5.2/topics/db/aggregation/
- Django model validation and constraints: https://docs.djangoproject.com/en/5.2/ref/models/instances/ and https://docs.djangoproject.com/en/5.2/ref/models/constraints/

Purchase commitment receipt and NGO feedback moderation are application-specific FreshTrack workflows. Reviews are tied to completed donation records and are not public until superuser moderation.
