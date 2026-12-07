"""Generate a complete, clearly labelled synthetic retail-food history dataset.

This dataset is for reproducible development/demo/training only. It is not real
merchant data and must not be used to claim real-world business accuracy.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

PRODUCTS = [
    {"sku": "DEMO-TOM-001", "product_name": "Tomatoes", "category": "Vegetables & Fruits", "unit": "kg", "base": 18.0, "price": 42.0, "capacity": 150.0, "season": 0.16},
    {"sku": "DEMO-MIL-001", "product_name": "Milk", "category": "Dairy & Eggs", "unit": "L", "base": 26.0, "price": 58.0, "capacity": 220.0, "season": 0.06},
    {"sku": "DEMO-SPN-001", "product_name": "Spinach", "category": "Vegetables & Fruits", "unit": "kg", "base": 9.0, "price": 35.0, "capacity": 90.0, "season": 0.19},
    {"sku": "DEMO-BAN-001", "product_name": "Bananas", "category": "Vegetables & Fruits", "unit": "kg", "base": 15.0, "price": 48.0, "capacity": 125.0, "season": 0.14},
    {"sku": "DEMO-BRD-001", "product_name": "Bread", "category": "Bakery", "unit": "pcs", "base": 31.0, "price": 32.0, "capacity": 240.0, "season": 0.05},
    {"sku": "DEMO-EGG-001", "product_name": "Eggs", "category": "Dairy & Eggs", "unit": "pcs", "base": 24.0, "price": 7.0, "capacity": 200.0, "season": 0.08},
    {"sku": "DEMO-RIC-001", "product_name": "Rice", "category": "Dry Goods & Grains", "unit": "kg", "base": 12.0, "price": 62.0, "capacity": 300.0, "season": 0.04},
    {"sku": "DEMO-YOG-001", "product_name": "Yogurt", "category": "Dairy & Eggs", "unit": "pcs", "base": 17.0, "price": 24.0, "capacity": 160.0, "season": 0.09},
    {"sku": "DEMO-CHK-001", "product_name": "Chicken", "category": "Meat & Seafood", "unit": "kg", "base": 13.0, "price": 245.0, "capacity": 100.0, "season": 0.12},
    {"sku": "DEMO-POT-001", "product_name": "Potatoes", "category": "Vegetables & Fruits", "unit": "kg", "base": 20.0, "price": 29.0, "capacity": 260.0, "season": 0.07},
    {"sku": "DEMO-APL-001", "product_name": "Apples", "category": "Vegetables & Fruits", "unit": "kg", "base": 11.0, "price": 115.0, "capacity": 110.0, "season": 0.18},
    {"sku": "DEMO-JUI-001", "product_name": "Orange Juice", "category": "Beverages", "unit": "L", "base": 8.0, "price": 95.0, "capacity": 75.0, "season": 0.22},
]


def generate(output: Path, start_date: str = "2023-10-26", end_date: str = "2026-10-24", seed: int = 20261025) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start=start_date, end=end_date, freq="D")
    rows: list[dict] = []
    for p_idx, product in enumerate(PRODUCTS):
        for day_idx, date in enumerate(dates):
            dow = date.dayofweek
            weekday_factor = [0.92, 0.94, 0.97, 1.00, 1.08, 1.23, 1.17][dow]
            annual_phase = 2 * np.pi * (date.dayofyear / 365.25)
            annual_factor = 1 + product["season"] * np.sin(annual_phase + p_idx * 0.49)
            yearly_growth = 1 + (0.055 * day_idx / max(1, len(dates) - 1))
            payday_factor = 1.07 if date.day in {1, 2, 3, 14, 15, 16, 29, 30, 31} else 1.0
            festive_factor = 1.0
            if date.month in {10, 11, 12} and p_idx in {0, 1, 3, 4, 5, 7, 11}:
                festive_factor = 1.10
            if date.month == 4 and product["product_name"] in {"Orange Juice", "Milk", "Yogurt"}:
                festive_factor = 1.12
            slow_moving_period = 0.88 if (day_idx // 70) % 5 == 2 else 1.0
            promo = 1.25 if (day_idx + p_idx * 11) % 47 in {0, 1, 2} else 1.0
            expected = product["base"] * weekday_factor * annual_factor * yearly_growth * payday_factor * festive_factor * slow_moving_period * promo
            noise = rng.normal(1.0, 0.105)
            sales = max(0.05, round(expected * noise, 3))
            # A purchase is a restock event; zero means no purchase that day, not missing data.
            purchase_qty = 0.0
            purchase_cycle = 3 + (p_idx % 4)
            if (day_idx + p_idx * 3) % purchase_cycle == 0:
                purchase_qty = round(max(sales * purchase_cycle * rng.uniform(0.92, 1.22), product["base"] * 0.4), 3)
            waste_probability = 0.12 if product["category"] in {"Vegetables & Fruits", "Dairy & Eggs", "Meat & Seafood", "Bakery"} else 0.035
            waste_qty = round(float(rng.uniform(0.1, min(2.3, max(0.11, sales * 0.12)))), 3) if rng.random() < waste_probability else 0.0
            on_hand = max(0.0, round(product["capacity"] * rng.uniform(0.16, 0.58) + purchase_qty * 0.28 - sales * rng.uniform(0.1, 0.45), 3))
            price = round(product["price"] * (1 + 0.025 * np.sin(annual_phase + p_idx) + rng.normal(0, 0.006)), 2)
            rows.append({
                "date": date.strftime("%Y-%m-%d"), "sku": product["sku"],
                "product_name": product["product_name"], "category": product["category"],
                "unit": product["unit"], "sales_quantity": sales,
                "purchase_quantity": purchase_qty, "waste_quantity": waste_qty,
                "unit_price": price, "on_hand_stock": on_hand,
                "storage_capacity": product["capacity"], "data_origin": "synthetic_demo",
            })
    frame = pd.DataFrame(rows)
    output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output, index=False, lineterminator="\n")
    return frame


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(Path(__file__).resolve().parents[1] / "data" / "synthetic_daily_sales.csv"))
    parser.add_argument("--start-date", default="2023-10-26")
    parser.add_argument("--end-date", default="2026-10-24")
    parser.add_argument("--seed", type=int, default=20261025)
    args = parser.parse_args()
    data = generate(Path(args.output), args.start_date, args.end_date, args.seed)
    print(f"Generated {len(data):,} complete synthetic rows across {data['sku'].nunique()} SKUs.")
    print(f"Date range: {data.date.min()} to {data.date.max()} | Missing values: {int(data.isna().sum().sum())}")
