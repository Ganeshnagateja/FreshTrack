from __future__ import annotations

import pandas as pd

from app.preprocessing import clean_dataset


def test_knn_imputation_cleans_optional_features_but_does_not_invent_sales_targets(tmp_path):
    rows = []
    for index, day in enumerate(pd.date_range("2025-01-01", periods=70, freq="D")):
        rows.append({
            "date": day.strftime("%Y-%m-%d"),
            "sku": "TEST-001",
            "product_name": "Test product",
            "category": "Test",
            "unit": "kg",
            "sales_quantity": "" if index == 10 else 4 + (index % 5),
            "purchase_quantity": "" if index in {5, 6} else (15 if index % 4 == 0 else 0),
            "waste_quantity": "",
            "unit_price": "" if index == 12 else 12.5,
            "on_hand_stock": 20 if index % 3 else "",
            "storage_capacity": 100,
            "data_origin": "test_fixture",
        })
    source = tmp_path / "input.csv"
    pd.DataFrame(rows).to_csv(source, index=False)
    cleaned, report = clean_dataset(source, tmp_path / "out", "knn")

    assert len(cleaned) == 69  # the missing demand target is dropped, never imputed
    assert cleaned.isna().sum().sum() == 0
    assert report["target_rows_imputed"] == 0
    assert report["rows_dropped_missing_invalid_or_negative_target"] == 1
    assert report["missing_after_cleaning"]["sales_quantity"] == 0
    assert report["imputation_methods"]["purchase_quantity"].startswith("KNNImputer")
    assert report["imputation_methods"]["waste_quantity"].startswith("all-missing optional feature")
    assert cleaned["waste_quantity_was_imputed"].all()
    assert cleaned["purchase_quantity_was_imputed"].any()
    assert (tmp_path / "out" / "cleaning_report.json").exists()
    assert (tmp_path / "out" / "cleaned_daily_sales.csv").exists()


def test_duplicate_product_date_rows_are_aggregated(tmp_path):
    source = tmp_path / "duplicate.csv"
    pd.DataFrame([
        {"date": "2025-01-01", "sku": "A", "sales_quantity": 2, "purchase_quantity": 0, "waste_quantity": 0},
        {"date": "2025-01-01", "sku": "A", "sales_quantity": 3, "purchase_quantity": 2, "waste_quantity": 0},
        {"date": "2025-01-02", "sku": "A", "sales_quantity": 4, "purchase_quantity": 0, "waste_quantity": 0},
    ]).to_csv(source, index=False)
    cleaned, report = clean_dataset(source, tmp_path / "out", "median")
    day1 = cleaned.loc[cleaned["date"] == "2025-01-01", "sales_quantity"].iloc[0]
    assert len(cleaned) == 2
    assert day1 == 5
    assert report["duplicate_product_date_rows_aggregated"] == 1


def test_negative_optional_feature_is_imputed_and_audited(tmp_path):
    rows = []
    for index, day in enumerate(pd.date_range("2025-03-01", periods=65, freq="D")):
        rows.append({
            "date": day.strftime("%Y-%m-%d"), "sku": "NEG-001",
            "sales_quantity": 5 + (index % 3), "purchase_quantity": -4 if index == 10 else 0,
            "waste_quantity": 0, "unit_price": 10, "on_hand_stock": 15,
            "storage_capacity": 50, "unit": "kg",
        })
    source = tmp_path / "negative.csv"
    pd.DataFrame(rows).to_csv(source, index=False)
    cleaned, report = clean_dataset(source, tmp_path / "out", "knn")
    row = cleaned.loc[cleaned["date"] == "2025-03-11"].iloc[0]
    assert row["purchase_quantity"] >= 0
    assert bool(row["purchase_quantity_was_imputed"]) is True
    assert report["missing_numeric_before"]["purchase_quantity"] == 0
    assert report["invalid_negative_numeric"]["purchase_quantity"] == 1
    assert report["missing_or_invalid_numeric_before_imputation"]["purchase_quantity"] == 1


def test_refuses_to_aggregate_mixed_units_for_same_sku(tmp_path):
    source = tmp_path / "mixed_units.csv"
    pd.DataFrame([
        {"date": "2025-01-01", "sku": "MIX-001", "sales_quantity": 2, "unit": "kg"},
        {"date": "2025-01-02", "sku": "MIX-001", "sales_quantity": 3, "unit": "pcs"},
    ]).to_csv(source, index=False)
    import pytest
    with pytest.raises(ValueError, match="multiple units"):
        clean_dataset(source, tmp_path / "out", "median")


def test_mean_and_median_strategies_produce_complete_numeric_features(tmp_path):
    import pytest

    rows = []
    for index, day in enumerate(pd.date_range("2025-04-01", periods=60, freq="D")):
        rows.append({
            "date": day.strftime("%Y-%m-%d"), "sku": "SIMPLE-001",
            "sales_quantity": 3 + (index % 4), "purchase_quantity": 0,
            "waste_quantity": 0, "unit_price": "" if index == 15 else 10 + (index % 2),
            "on_hand_stock": 12, "storage_capacity": 40, "unit": "kg",
        })
    source = tmp_path / "simple-imputation.csv"
    pd.DataFrame(rows).to_csv(source, index=False)

    for strategy in ("mean", "median"):
        cleaned, report = clean_dataset(source, tmp_path / strategy, strategy)
        assert cleaned.isna().sum().sum() == 0
        assert report["imputation_methods"]["unit_price"] == f"SimpleImputer({strategy})"
        assert bool(cleaned.loc[cleaned["date"] == "2025-04-16", "unit_price_was_imputed"].iloc[0]) is True


def test_absent_calendar_row_is_zero_filled_only_after_explicit_confirmation(tmp_path):
    dates = pd.date_range("2025-06-01", periods=65, freq="D")
    rows = []
    for index, day in enumerate(dates):
        if index == 12:
            continue  # the entire source row is absent, not an invalid target
        rows.append({
            "date": day.strftime("%Y-%m-%d"), "sku": "GAP-001",
            "sales_quantity": 4 + index % 4, "purchase_quantity": 0,
            "waste_quantity": 0, "unit_price": 10, "on_hand_stock": 15,
            "storage_capacity": 40, "unit": "kg",
        })
    source = tmp_path / "absent-day.csv"
    pd.DataFrame(rows).to_csv(source, index=False)

    not_filled, report_no_fill = clean_dataset(source, tmp_path / "no-fill", "knn")
    assert len(not_filled) == 64
    assert report_no_fill["remaining_daily_gaps_by_sku"] == {"GAP-001": 1}
    assert report_no_fill["daily_continuity_passed"] is False

    filled, report_filled = clean_dataset(source, tmp_path / "filled", "knn", assume_missing_zero=True)
    gap = filled.loc[filled["date"] == "2025-06-13"].iloc[0]
    assert len(filled) == 65
    assert float(gap["sales_quantity"]) == 0.0
    assert bool(gap["row_created_for_missing_date"]) is True
    assert report_filled["filled_missing_dates_as_zero"] == 1
    assert report_filled["daily_continuity_passed"] is True
    assert report_filled["remaining_daily_gaps_by_sku"] == {}


def test_invalid_sales_target_is_never_zero_filled_even_with_confirmation(tmp_path):
    rows = []
    for index, day in enumerate(pd.date_range("2025-07-01", periods=65, freq="D")):
        rows.append({
            "date": day.strftime("%Y-%m-%d"), "sku": "BAD-TARGET-001",
            "sales_quantity": "" if index == 15 else 3 + index % 5,
            "purchase_quantity": 0, "waste_quantity": 0, "unit_price": 8,
            "on_hand_stock": 10, "storage_capacity": 30, "unit": "kg",
        })
    source = tmp_path / "invalid-target.csv"
    pd.DataFrame(rows).to_csv(source, index=False)
    cleaned, report = clean_dataset(source, tmp_path / "invalid-target-out", "median", assume_missing_zero=True)
    assert len(cleaned) == 64
    assert "2025-07-16" not in set(cleaned["date"])
    assert report["gaps_blocked_by_invalid_targets_by_sku"] == {"BAD-TARGET-001": 1}
    assert report["remaining_daily_gaps_by_sku"] == {"BAD-TARGET-001": 1}
    assert report["daily_continuity_passed"] is False
    assert report["target_rows_imputed"] == 0
