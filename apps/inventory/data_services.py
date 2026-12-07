import csv
import io
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import HistoricalRecord, InventoryItem

HISTORICAL_CSV_COLUMNS = [
    "record_type", "record_date", "sku", "item_id", "quantity", "unit",
    "reference", "unit_price", "waste_reason", "source", "notes",
]

_ZERO_QTY = Decimal("0.000")
_ZERO_MONEY = Decimal("0.00")


def historical_csv_template_text():
    """Return a header-only template so no placeholder record is accidentally imported."""
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=HISTORICAL_CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    return buffer.getvalue()


def _field_clean(field_name, raw_value):
    field = HistoricalRecord._meta.get_field(field_name)
    return field.clean(raw_value, None)


def _resolve_item(organization, sku, item_id):
    """Resolve a workspace-owned item and reject conflicting identifiers."""
    item_by_sku = None
    item_by_id = None
    if sku:
        matches = list(InventoryItem.objects.filter(organization=organization, sku__iexact=sku).select_related("category")[:2])
        if not matches:
            raise ValueError(f"No inventory item with SKU '{sku}' exists in this workspace.")
        if len(matches) > 1:
            raise ValueError(f"SKU '{sku}' is ambiguous because multiple items differ only by letter case. Use item_id instead.")
        item_by_sku = matches[0]
    if item_id:
        if not item_id.isdigit():
            raise ValueError("item_id must be a numeric inventory ID.")
        try:
            item_by_id = InventoryItem.objects.select_related("category").get(organization=organization, pk=int(item_id))
        except InventoryItem.DoesNotExist:
            raise ValueError(f"Inventory item ID '{item_id}' was not found in this workspace.")
    if item_by_sku and item_by_id and item_by_sku.pk != item_by_id.pk:
        raise ValueError("The supplied sku and item_id refer to different inventory items. Provide one identifier or make them match.")
    item = item_by_sku or item_by_id
    if item:
        return item
    raise ValueError("Provide either sku or item_id so this record can be linked to an inventory item.")


def import_historical_csv(uploaded_file, *, organization, actor):
    """Validate and import historical sale/purchase/waste rows independently.

    Expected one row per item-level event. A non-empty reference must uniquely
    identify one record within the workspace and record type, so re-imports are
    detectable. Valid rows are kept if other rows fail.
    """
    raw_bytes = uploaded_file.read()
    try:
        raw_text = raw_bytes.decode("utf-8-sig")
    except (UnicodeDecodeError, AttributeError):
        raise ValueError("Could not read the file as UTF-8 CSV. Save the file as UTF-8 and try again.")

    reader = csv.DictReader(io.StringIO(raw_text, newline=""))
    if not reader.fieldnames:
        raise ValueError("The CSV is empty or has no header row.")
    headers = [str(value or "").strip().lower() for value in reader.fieldnames]
    if len(headers) != len(set(headers)):
        raise ValueError("The CSV contains duplicate column headers. Keep each header exactly once.")
    required = {"record_type", "record_date", "quantity", "unit"}
    missing = sorted(required - set(headers))
    if missing:
        raise ValueError("Missing required column(s): " + ", ".join(missing) + ". Download the supplied template.")
    if not ({"sku", "item_id"} & set(headers)):
        raise ValueError("Include at least one identifier column: sku or item_id.")

    result = {"rows_seen": 0, "imported": 0, "errors": []}
    today = timezone.localdate()
    normalized_types = {
        "sale": HistoricalRecord.RecordType.SALE,
        "sales": HistoricalRecord.RecordType.SALE,
        "purchase": HistoricalRecord.RecordType.PURCHASE,
        "purchases": HistoricalRecord.RecordType.PURCHASE,
        "receipt": HistoricalRecord.RecordType.PURCHASE,
        "receipts": HistoricalRecord.RecordType.PURCHASE,
        "waste": HistoricalRecord.RecordType.WASTE,
        "wasted": HistoricalRecord.RecordType.WASTE,
    }
    valid_sources = {value for value, _label in HistoricalRecord.Source.choices}

    for line_number, raw_row in enumerate(reader, start=2):
        extra_values = raw_row.get(None)
        if extra_values and any(str(value or "").strip() for value in extra_values):
            result["rows_seen"] += 1
            result["errors"].append({
                "line": line_number,
                "message": "This row contains more values than the header. Check extra commas or use the supplied template.",
            })
            continue
        row = {str(key or "").strip().lower(): str(value or "").strip() for key, value in raw_row.items() if key is not None}
        if not any(row.values()):
            continue
        result["rows_seen"] += 1
        try:
            record_type_key = row.get("record_type", "").lower()
            record_type = normalized_types.get(record_type_key)
            if not record_type:
                raise ValueError("record_type must be sale, purchase, or waste.")

            date_text = row.get("record_date", "")
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_text):
                raise ValueError("record_date must use YYYY-MM-DD format.")
            try:
                record_date = date.fromisoformat(date_text)
            except (TypeError, ValueError):
                raise ValueError("record_date must be a valid calendar date in YYYY-MM-DD format.")
            if record_date > today:
                raise ValueError("record_date cannot be in the future for historical activity.")

            item = _resolve_item(organization, row.get("sku", ""), row.get("item_id", ""))
            unit = row.get("unit", "")
            valid_units = {value for value, _label in InventoryItem.Unit.choices}
            if unit not in valid_units:
                raise ValueError("unit must be one of: " + ", ".join(sorted(valid_units)) + ".")
            if unit != item.unit:
                raise ValueError(f"Unit '{unit}' does not match {item.name}'s configured unit '{item.unit}'. No conversion is performed.")

            try:
                quantity = _field_clean("quantity", Decimal(row.get("quantity", "")))
            except (InvalidOperation, TypeError, ValidationError):
                raise ValueError("quantity must be a positive number with at most three decimal places.")
            if quantity <= 0:
                raise ValueError("quantity must be greater than zero.")

            price_text = row.get("unit_price", "")
            unit_price = None
            if price_text:
                try:
                    unit_price = _field_clean("unit_price", Decimal(price_text))
                except (InvalidOperation, TypeError, ValidationError):
                    raise ValueError("unit_price must be a non-negative number with at most two decimal places.")
                if unit_price < 0:
                    raise ValueError("unit_price cannot be negative.")

            source = (row.get("source") or HistoricalRecord.Source.CSV).lower()
            if source not in valid_sources:
                raise ValueError("source must be manual, csv, pos, other, or demo.")
            reference = row.get("reference", "")
            if len(reference) > 100:
                raise ValueError("reference must be 100 characters or fewer.")
            if len(row.get("waste_reason", "")) > 160:
                raise ValueError("waste_reason must be 160 characters or fewer.")
            if len(row.get("notes", "")) > 240:
                raise ValueError("notes must be 240 characters or fewer.")
            if reference and HistoricalRecord.objects.filter(
                organization=organization, record_type=record_type, reference=reference
            ).exists():
                raise ValueError(f"Reference '{reference}' already exists for {record_type} in this workspace.")

            with transaction.atomic():
                HistoricalRecord.objects.create(
                    organization=organization,
                    item=item,
                    record_type=record_type,
                    record_date=record_date,
                    quantity=quantity,
                    unit=unit,
                    reference=reference,
                    unit_price=unit_price,
                    waste_reason=row.get("waste_reason", ""),
                    source=source,
                    notes=row.get("notes", ""),
                    created_by=actor,
                )
            result["imported"] += 1
        except (ValueError, ValidationError) as exc:
            result["errors"].append({"line": line_number, "message": str(exc)})
        except IntegrityError:
            result["errors"].append({"line": line_number, "message": "Database constraint rejected this row. Check duplicate references and quantity/price values."})
    if result["rows_seen"] == 0:
        raise ValueError("The CSV has a valid header but no non-empty data rows. Add historical records before importing.")
    return result


def _empty_daily_row(item, day, *, zero_filled=False):
    return {
        "item_id": item.pk,
        "sku": item.sku or f"ITEM-{item.pk}",
        "item_name": item.name,
        "category": item.category.name,
        "unit": item.unit,
        "period_start": day,
        "period_end": day,
        "sales_quantity": _ZERO_QTY,
        "purchase_quantity": _ZERO_QTY,
        "waste_quantity": _ZERO_QTY,
        "sales_value": _ZERO_MONEY,
        "purchase_value": _ZERO_MONEY,
        "sales_records": 0,
        "purchase_records": 0,
        "waste_records": 0,
        "sales_unpriced_records": 0,
        "purchase_unpriced_records": 0,
        "record_count": 0,
        "observed_days": 0,
        "zero_filled_days": 1 if zero_filled else 0,
        "_item_id": item.pk,
        "_period_date": day,
    }


def build_historical_dataset(*, organization, start_date, end_date, grain="daily", item_id=None, fill_missing_dates=False):
    """Produce deterministic daily/weekly aggregates; no ML or forecasting is performed."""
    if grain not in {"daily", "weekly"}:
        raise ValueError("grain must be 'daily' or 'weekly'.")
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date.")
    if (end_date - start_date).days > 1825:
        raise ValueError("The dataset date range must be five years or less.")

    queryset = HistoricalRecord.objects.filter(
        organization=organization, record_date__gte=start_date, record_date__lte=end_date
    ).select_related("item", "item__category").order_by("record_date", "pk")
    if item_id:
        queryset = queryset.filter(item_id=item_id)

    grouped = {}
    metadata = {}
    for record in queryset.iterator(chunk_size=2000):
        item = record.item
        key = (item.pk, record.record_date)
        metadata[item.pk] = item
        if key not in grouped:
            row = _empty_daily_row(item, record.record_date)
            row["observed_days"] = 1
            grouped[key] = row
        row = grouped[key]
        row["record_count"] += 1
        if record.record_type == HistoricalRecord.RecordType.SALE:
            row["sales_quantity"] += record.quantity
            row["sales_records"] += 1
            if record.unit_price is None:
                row["sales_unpriced_records"] += 1
            else:
                row["sales_value"] += record.total_value
        elif record.record_type == HistoricalRecord.RecordType.PURCHASE:
            row["purchase_quantity"] += record.quantity
            row["purchase_records"] += 1
            if record.unit_price is None:
                row["purchase_unpriced_records"] += 1
            else:
                row["purchase_value"] += record.total_value
        elif record.record_type == HistoricalRecord.RecordType.WASTE:
            row["waste_quantity"] += record.quantity
            row["waste_records"] += 1

    daily_rows = list(grouped.values())
    if fill_missing_dates and daily_rows:
        dates_by_item = defaultdict(list)
        for row in daily_rows:
            dates_by_item[row["_item_id"]].append(row["_period_date"])
        for product_id, dates in dates_by_item.items():
            first_day, last_day = min(dates), max(dates)
            cursor = first_day
            item = metadata[product_id]
            while cursor <= last_day:
                key = (product_id, cursor)
                if key not in grouped:
                    row = _empty_daily_row(item, cursor, zero_filled=True)
                    grouped[key] = row
                cursor += timedelta(days=1)
        daily_rows = list(grouped.values())

    daily_rows.sort(key=lambda row: (row["item_name"].casefold(), row["_period_date"]))
    if grain == "daily":
        output = daily_rows
    else:
        buckets = {}
        sum_fields = (
            "sales_quantity", "purchase_quantity", "waste_quantity", "sales_value", "purchase_value",
            "sales_records", "purchase_records", "waste_records", "sales_unpriced_records",
            "purchase_unpriced_records", "record_count", "observed_days", "zero_filled_days",
        )
        for row in daily_rows:
            day = row["_period_date"]
            week_monday = day - timedelta(days=day.weekday())
            key = (row["_item_id"], week_monday)
            if key not in buckets:
                item = metadata[row["_item_id"]]
                period_start = max(week_monday, start_date)
                period_end = min(week_monday + timedelta(days=6), end_date)
                bucket = _empty_daily_row(item, period_start)
                bucket["period_start"] = period_start
                bucket["period_end"] = period_end
                bucket["_period_date"] = week_monday
                bucket["observed_days"] = 0
                bucket["zero_filled_days"] = 0
                buckets[key] = bucket
            target = buckets[key]
            for field in sum_fields:
                target[field] += row[field]
        output = list(buckets.values())
        output.sort(key=lambda row: (row["item_name"].casefold(), row["_period_date"]))

    # Internal helper keys are only used for grouping/sorting, not exported.
    for row in output:
        row.pop("_item_id", None)
        row.pop("_period_date", None)
        row["sales_value"] = row["sales_value"].quantize(_ZERO_MONEY)
        row["purchase_value"] = row["purchase_value"].quantize(_ZERO_MONEY)
    return output
