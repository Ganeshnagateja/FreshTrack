"""Data validation and auditable missing-feature imputation for forecasting.

Demand targets are never imputed. Optional numeric covariates may use KNN, mean,
or median imputation, with row-level flags and a JSON cleaning report. Training
requires a continuous daily series per SKU; absent dates are zero-filled only
when the operator explicitly confirms the source covers the complete period.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import KNNImputer, SimpleImputer
from sklearn.preprocessing import StandardScaler

REQUIRED = ("date", "sku", "sales_quantity")
OPTIONAL_TEXT = ("product_name", "category", "unit", "data_origin")
NUMERIC_FEATURES = ("purchase_quantity", "waste_quantity", "unit_price", "on_hand_stock", "storage_capacity")


def clean_dataset(
    input_path: str | Path,
    output_dir: str | Path,
    imputation_strategy: str = "knn",
    *,
    assume_missing_zero: bool = False,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Return cleaned daily records and a provenance-rich report.

    ``assume_missing_zero`` fills calendar dates absent from the file between a
    SKU's first and last known dates with zero sales/receipts/waste. It will not
    fill dates whose sales target existed but was missing, invalid, or negative;
    those are data-quality failures that must be corrected before training.
    """
    if imputation_strategy not in {"knn", "median", "mean"}:
        raise ValueError("imputation_strategy must be knn, median, or mean")
    source = pd.read_csv(input_path)
    report: dict[str, Any] = {
        "input_file": Path(input_path).name,
        "rows_received": int(len(source)),
        "columns_received": list(source.columns),
        "imputation_strategy": imputation_strategy,
        "assume_missing_zero": bool(assume_missing_zero),
        "target_policy": "Rows with missing, invalid, or negative sales_quantity are dropped; demand targets are never imputed. A date with an invalid target is never silently converted to zero.",
        "warnings": [],
    }
    missing_required = [column for column in REQUIRED if column not in source.columns]
    if missing_required:
        raise ValueError(f"Input dataset is missing required columns: {', '.join(missing_required)}")

    data = source.copy()
    data["date"] = pd.to_datetime(data["date"], errors="coerce").dt.normalize()
    data["sku"] = data["sku"].fillna("").astype(str).str.strip()
    data["sales_quantity"] = pd.to_numeric(data["sales_quantity"], errors="coerce")
    bad_date = data["date"].isna()
    bad_sku = data["sku"].eq("")
    bad_target = data["sales_quantity"].isna() | ~np.isfinite(data["sales_quantity"]) | (data["sales_quantity"] < 0)

    # Track bad-target (SKU, date) keys before dropping rows. If another row for
    # the same key exists, we drop the whole product/day rather than silently
    # training on a partial daily total.
    valid_identity = ~(bad_date | bad_sku)
    invalid_target_keys = {
        (str(sku), pd.Timestamp(day))
        for sku, day in zip(data.loc[bad_target & valid_identity, "sku"], data.loc[bad_target & valid_identity, "date"])
    }
    report["rows_dropped_invalid_date"] = int(bad_date.sum())
    report["rows_dropped_missing_sku"] = int(bad_sku.sum())
    report["rows_dropped_missing_invalid_or_negative_target"] = int(bad_target.sum())
    data = data.loc[~(bad_date | bad_sku | bad_target)].copy()
    if invalid_target_keys and not data.empty:
        keys = list(zip(data["sku"].astype(str), pd.to_datetime(data["date"])))
        invalid_day_mask = pd.Series([key in invalid_target_keys for key in keys], index=data.index)
        report["additional_rows_dropped_due_to_invalid_duplicate_day"] = int(invalid_day_mask.sum())
        data = data.loc[~invalid_day_mask].copy()
    else:
        report["additional_rows_dropped_due_to_invalid_duplicate_day"] = 0
    if data.empty:
        raise ValueError("No valid rows remain after validating date, SKU and sales_quantity. Demand targets are not imputed.")

    # Ensure consistent schema so the cleaned export always has all fields.
    for column, default in (("product_name", None), ("category", "Unknown"), ("unit", "pcs"), ("data_origin", "imported")):
        if column not in data:
            data[column] = default if default is not None else data["sku"]
    data["product_name"] = data["product_name"].fillna(data["sku"]).astype(str).str.strip().replace("", np.nan).fillna(data["sku"])
    data["category"] = data["category"].fillna("Unknown").astype(str).str.strip().replace("", "Unknown")
    data["unit"] = data["unit"].fillna("pcs").astype(str).str.strip().replace("", "pcs")
    data["data_origin"] = data["data_origin"].fillna("imported").astype(str)

    for column in NUMERIC_FEATURES:
        if column not in data:
            data[column] = np.nan
        data[column] = pd.to_numeric(data[column], errors="coerce")
    raw_missing = {column: int(data[column].isna().sum()) for column in NUMERIC_FEATURES}
    negative_invalid = {column: int((data[column] < 0).fillna(False).sum()) for column in NUMERIC_FEATURES}
    for column in NUMERIC_FEATURES:
        invalid = ~np.isfinite(data[column]) | (data[column] < 0)
        data.loc[invalid, column] = np.nan
    before_missing = {column: int(data[column].isna().sum()) for column in NUMERIC_FEATURES}
    imputation_methods: dict[str, str] = {}
    numeric = data.loc[:, NUMERIC_FEATURES].astype(float)
    missing_masks = {column: numeric[column].isna().to_numpy(copy=True) for column in NUMERIC_FEATURES}

    # Optional covariates may be imputed; target demand is never imputed.
    all_empty = [column for column in NUMERIC_FEATURES if numeric[column].notna().sum() == 0]
    observed_cols = [column for column in NUMERIC_FEATURES if column not in all_empty]
    for column in all_empty:
        numeric[column] = 0.0
        imputation_methods[column] = "all-missing optional feature: set to 0 and flagged in the cleaning report"
        report["warnings"].append(f"Optional field '{column}' is entirely missing; values were set to 0 for a complete export and flagged in this report.")

    if observed_cols:
        values = numeric[observed_cols].to_numpy(dtype=float)
        if np.isnan(values).any():
            if imputation_strategy == "knn":
                scaler = StandardScaler()
                scaled = scaler.fit_transform(values)
                imputer = KNNImputer(n_neighbors=min(5, max(1, len(data) - 1)), weights="distance", keep_empty_features=True)
                imputed = scaler.inverse_transform(imputer.fit_transform(scaled))
                for index, column in enumerate(observed_cols):
                    numeric[column] = imputed[:, index]
                    imputation_methods[column] = "KNNImputer (standardized feature space)" if before_missing[column] else "unchanged"
            else:
                strategy = "median" if imputation_strategy == "median" else "mean"
                simple = SimpleImputer(strategy=strategy, keep_empty_features=True)
                imputed = simple.fit_transform(values)
                for index, column in enumerate(observed_cols):
                    numeric[column] = imputed[:, index]
                    imputation_methods[column] = f"SimpleImputer({strategy})" if before_missing[column] else "unchanged"
        else:
            for column in observed_cols:
                imputation_methods[column] = "no missing values"

    for column in NUMERIC_FEATURES:
        numeric[column] = pd.to_numeric(numeric[column], errors="coerce").replace([np.inf, -np.inf], np.nan)
        if numeric[column].isna().any():
            nonnull = numeric[column].dropna()
            fallback = float(nonnull.median()) if not nonnull.empty else 0.0
            numeric[column] = numeric[column].fillna(fallback)
            imputation_methods[column] = imputation_methods.get(column, "") + f"; final median fallback={fallback:g}"
        data[column] = numeric[column].to_numpy(dtype=float)
        data[f"{column}_was_imputed"] = missing_masks[column]

    # A SKU must represent one consistent unit.
    unit_counts = data.groupby("sku")["unit"].nunique(dropna=False)
    mixed_units = unit_counts[unit_counts > 1].index.astype(str).tolist()
    if mixed_units:
        preview = ", ".join(mixed_units[:8])
        suffix = " …" if len(mixed_units) > 8 else ""
        raise ValueError(f"SKU(s) contain multiple units and cannot be safely aggregated: {preview}{suffix}. Normalize units or use separate SKUs.")

    data["date"] = pd.to_datetime(data["date"]).dt.strftime("%Y-%m-%d")
    before_dupes = len(data)
    aggregations = {
        "product_name": "first", "category": "first", "unit": "first",
        "sales_quantity": "sum", "purchase_quantity": "sum", "waste_quantity": "sum",
        "unit_price": "mean", "on_hand_stock": "last", "storage_capacity": "max", "data_origin": "first",
        **{f"{column}_was_imputed": "max" for column in NUMERIC_FEATURES},
    }
    data = data.groupby(["sku", "date"], as_index=False, sort=True).agg(aggregations)
    report["duplicate_product_date_rows_aggregated"] = int(before_dupes - len(data))
    data["date"] = pd.to_datetime(data["date"]).dt.strftime("%Y-%m-%d")
    data["row_created_for_missing_date"] = False
    data = data.sort_values(["sku", "date"]).reset_index(drop=True)

    # Assess per-SKU calendar continuity. Fill only truly absent days and only
    # when the operator explicitly confirms that omitted days mean zero activity.
    gap_counts: dict[str, int] = {}
    invalid_gap_counts: dict[str, int] = {}
    fill_rows: list[dict[str, Any]] = []
    remaining_gap_counts: dict[str, int] = {}
    filled_count = 0
    for sku, group in data.groupby("sku", sort=True):
        observed = {pd.Timestamp(value).normalize() for value in group["date"]}
        first = min(observed)
        last = max(observed)
        missing_days = [day for day in pd.date_range(first, last, freq="D") if day not in observed]
        blocked = [day for day in missing_days if (str(sku), pd.Timestamp(day).normalize()) in invalid_target_keys]
        gap_counts[str(sku)] = len(missing_days)
        invalid_gap_counts[str(sku)] = len(blocked)
        fillable = [day for day in missing_days if day not in blocked] if assume_missing_zero else []
        if fillable:
            # Carry non-target metadata forward; no future transaction or waste
            # is invented. State-level optional features are flagged as imputed.
            last_row = group.iloc[-1].to_dict()
            for day in fillable:
                row = dict(last_row)
                row["date"] = day.strftime("%Y-%m-%d")
                row["sales_quantity"] = 0.0
                row["purchase_quantity"] = 0.0
                row["waste_quantity"] = 0.0
                row["on_hand_stock"] = float(group["on_hand_stock"].median()) if group["on_hand_stock"].notna().any() else 0.0
                row["unit_price"] = float(group["unit_price"].median()) if group["unit_price"].notna().any() else 0.0
                row["storage_capacity"] = float(group["storage_capacity"].max()) if group["storage_capacity"].notna().any() else 0.0
                row["row_created_for_missing_date"] = True
                for column in NUMERIC_FEATURES:
                    row[f"{column}_was_imputed"] = True
                fill_rows.append(row)
            filled_count += len(fillable)
        unresolved = len(missing_days) - len(fillable)
        if unresolved:
            remaining_gap_counts[str(sku)] = unresolved

    report["daily_gaps_by_sku"] = {sku: count for sku, count in gap_counts.items() if count}
    report["gaps_blocked_by_invalid_targets_by_sku"] = {sku: count for sku, count in invalid_gap_counts.items() if count}
    report["filled_missing_dates_as_zero"] = int(filled_count)
    report["remaining_daily_gaps_by_sku"] = remaining_gap_counts
    report["daily_continuity_passed"] = not remaining_gap_counts
    if report["daily_gaps_by_sku"] and not assume_missing_zero:
        report["warnings"].append("Daily date gaps remain. Training is blocked unless the source is complete and you explicitly pass --assume-missing-zero.")
    if any(invalid_gap_counts.values()):
        report["warnings"].append("Some missing dates correspond to rows with invalid/missing/negative sales targets. These dates were not zero-filled; correct or remove those source-data errors before training.")
    if fill_rows:
        data = pd.concat([data, pd.DataFrame(fill_rows)], ignore_index=True)
        data = data.sort_values(["sku", "date"]).reset_index(drop=True)

    report["rows_after_cleaning"] = int(len(data))
    report["sku_count"] = int(data["sku"].nunique())
    report["date_start"] = str(data["date"].min())
    report["date_end"] = str(data["date"].max())
    report["missing_numeric_before"] = raw_missing
    report["invalid_negative_numeric"] = negative_invalid
    report["missing_or_invalid_numeric_before_imputation"] = before_missing
    report["imputation_methods"] = imputation_methods
    report["missing_after_cleaning"] = {column: int(data[column].isna().sum()) for column in data.columns}
    report["target_rows_imputed"] = 0
    report["target_missing_after_cleaning"] = int(data["sales_quantity"].isna().sum())
    report["zero_filled_row_count"] = int(data["row_created_for_missing_date"].sum())

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data.to_csv(out_dir / "cleaned_daily_sales.csv", index=False, lineterminator="\n")
    (out_dir / "cleaning_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return data, report
