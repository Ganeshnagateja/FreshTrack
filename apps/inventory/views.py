import csv
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.decorators import tenant_required
from .forms import (APIKeyForm, CSVImportForm, HistoricalCSVImportForm, HistoricalDatasetForm, HistoricalRecordForm, InventoryItemForm, StockAdjustmentForm)
from .models import ExpiryAlert, FoodCategory, HistoricalRecord, InventoryItem, InventoryTransaction, OrganizationAPIKey
from .services import CSV_COLUMNS, create_transaction, import_inventory_csv
from .data_services import HISTORICAL_CSV_COLUMNS, build_historical_dataset, historical_csv_template_text, import_historical_csv


def _active_items(organization):
    return InventoryItem.objects.filter(organization=organization).exclude(status=InventoryItem.Status.DISCARDED)


@tenant_required
def dashboard(request):
    organization = request.user.organization
    today = timezone.localdate()
    items = _active_items(organization).select_related("category")
    total_count = items.count()
    expired = items.filter(status=InventoryItem.Status.ACTIVE, expiry_date__lt=today).count()
    low_stock = items.filter(quantity__lte=F("reorder_level")).count()
    date_window = items.filter(status=InventoryItem.Status.ACTIVE, expiry_date__gte=today, expiry_date__lte=today + timedelta(days=365))
    expiring_items = [item for item in date_window if item.expiry_state == "expiring"]
    expired_items = list(items.filter(status=InventoryItem.Status.ACTIVE, expiry_date__lt=today).select_related("category").order_by("expiry_date")[:6])
    expiring_items = sorted(expiring_items, key=lambda item: item.expiry_date)[:6]
    recent_transactions = InventoryTransaction.objects.filter(organization=organization).select_related("item", "actor")[:7]
    category_counts = FoodCategory.objects.annotate(
        item_count=Count("inventory_items", filter=Q(inventory_items__organization=organization) & ~Q(inventory_items__status=InventoryItem.Status.DISCARDED)),
        quantity_total=Sum("inventory_items__quantity", filter=Q(inventory_items__organization=organization) & ~Q(inventory_items__status=InventoryItem.Status.DISCARDED)),
    ).order_by("-item_count", "name")
    context = {
        "active_nav": "dashboard",
        "total_count": total_count,
        "expired_count": expired,
        "expiring_count": len(expiring_items),
        "low_stock_count": low_stock,
        "expired_items": expired_items,
        "expiring_items": expiring_items,
        "recent_transactions": recent_transactions,
        "category_counts": category_counts,
        "today": today,
    }
    return render(request, "inventory/dashboard.html", context)


@tenant_required
def inventory_list(request):
    organization = request.user.organization
    queryset = _active_items(organization).select_related("category")
    query = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "").strip()
    expiry_filter = request.GET.get("expiry", "").strip()
    stock_filter = request.GET.get("stock", "").strip()
    if query:
        queryset = queryset.filter(Q(name__icontains=query) | Q(sku__icontains=query) | Q(barcode__icontains=query))
    if category_id.isdigit():
        queryset = queryset.filter(category_id=int(category_id))
    if stock_filter == "low":
        queryset = queryset.filter(quantity__lte=F("reorder_level"))
    elif stock_filter == "in-stock":
        queryset = queryset.filter(status=InventoryItem.Status.ACTIVE)
    today = timezone.localdate()
    if expiry_filter == "expired":
        queryset = queryset.filter(status=InventoryItem.Status.ACTIVE, expiry_date__lt=today)
    elif expiry_filter == "expiring":
        queryset = queryset.filter(status=InventoryItem.Status.ACTIVE, expiry_date__gte=today, expiry_date__lte=today + timedelta(days=365))
        queryset = [item for item in queryset if item.expiry_state == "expiring"]
    elif expiry_filter == "no-date":
        queryset = queryset.filter(expiry_date__isnull=True)
    queryset = list(queryset)
    queryset.sort(key=lambda item: (item.expiry_date is None, item.expiry_date or today + timedelta(days=9999), item.name.lower()))
    from django.core.paginator import Paginator
    page_obj = Paginator(queryset, 15).get_page(request.GET.get("page"))
    return render(request, "inventory/list.html", {
        "active_nav": "inventory", "page_obj": page_obj, "items": page_obj.object_list,
        "categories": FoodCategory.objects.all(), "q": query, "selected_category": category_id,
        "expiry_filter": expiry_filter, "stock_filter": stock_filter,
    })


@tenant_required
def inventory_create(request):
    form = InventoryItemForm(request.POST or None, organization=request.user.organization)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            item = form.save(commit=False)
            item.organization = request.user.organization
            item.created_by = request.user
            item.status = InventoryItem.Status.ACTIVE if item.quantity > 0 else InventoryItem.Status.DEPLETED
            item.save()
            create_transaction(
                item=item, organization=item.organization, actor=request.user,
                kind=InventoryTransaction.Kind.CREATED, delta=item.quantity, after=item.quantity,
                note="Created manually",
            )
        messages.success(request, f"{item.name} was added to inventory.")
        return redirect("inventory_list")
    return render(request, "inventory/item_form.html", {"active_nav": "inventory", "form": form, "page_title": "Add inventory item", "submit_label": "Save item"})


@tenant_required
def inventory_update(request, pk):
    item = get_object_or_404(InventoryItem, pk=pk, organization=request.user.organization)
    if item.status == InventoryItem.Status.DISCARDED:
        messages.error(request, "Archived items cannot be edited.")
        return redirect("inventory_list")
    before = item.quantity
    form = InventoryItemForm(request.POST or None, instance=item, organization=request.user.organization)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            updated = form.save(commit=False)
            if updated.quantity <= 0:
                updated.status = InventoryItem.Status.DEPLETED
            elif updated.status == InventoryItem.Status.DEPLETED:
                updated.status = InventoryItem.Status.ACTIVE
            updated.save()
            delta = updated.quantity - before
            if delta:
                create_transaction(
                    item=updated, organization=updated.organization, actor=request.user,
                    kind=InventoryTransaction.Kind.ADJUSTED, delta=delta, after=updated.quantity,
                    note="Quantity changed while editing item",
                )
        messages.success(request, f"{item.name} was updated.")
        return redirect("inventory_list")
    return render(request, "inventory/item_form.html", {"active_nav": "inventory", "form": form, "page_title": f"Edit {item.name}", "submit_label": "Save changes", "item": item})


@tenant_required
def stock_adjustment(request, pk):
    item = get_object_or_404(InventoryItem, pk=pk, organization=request.user.organization)
    form = StockAdjustmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        action = form.cleaned_data["action"]
        amount = form.cleaned_data["quantity"]
        with transaction.atomic():
            item = get_object_or_404(
                InventoryItem.objects.select_for_update(),
                pk=pk,
                organization=request.user.organization,
            )
            if item.status == InventoryItem.Status.DISCARDED:
                form.add_error(None, "Archived items cannot be adjusted.")
            elif action in {"used", "wasted"} and amount > item.quantity:
                form.add_error("quantity", f"Only {item.quantity} {item.get_unit_display()} is currently recorded in stock.")
            else:
                before = item.quantity
                delta = amount if action == "received" else -amount
                item.quantity = before + delta
                item.status = InventoryItem.Status.ACTIVE if item.quantity > 0 else InventoryItem.Status.DEPLETED
                item.save(update_fields=["quantity", "status", "updated_at"])
                kind = {
                    "received": InventoryTransaction.Kind.RECEIVED,
                    "used": InventoryTransaction.Kind.USED,
                    "wasted": InventoryTransaction.Kind.WASTED,
                }[action]
                movement = create_transaction(
                    item=item, organization=item.organization, actor=request.user,
                    kind=kind, delta=delta, after=item.quantity, note=form.cleaned_data["note"],
                )
                # Confirmed receipts and waste are also dated historical observations.
                # The used/sell action is not assumed to be a POS sale: it may represent
                # kitchen use or another internal stock movement.
                if action in {"received", "wasted"}:
                    record_type = (
                        HistoricalRecord.RecordType.PURCHASE
                        if action == "received" else HistoricalRecord.RecordType.WASTE
                    )
                    HistoricalRecord.objects.create(
                        organization=item.organization,
                        item=item,
                        record_type=record_type,
                        record_date=timezone.localdate(),
                        quantity=amount,
                        unit=item.unit,
                        reference=f"STOCK-{action.upper()}-{movement.pk}",
                        source=HistoricalRecord.Source.MANUAL,
                        waste_reason=(form.cleaned_data["note"] or "Stock adjustment marked as waste")[:160] if action == "wasted" else "",
                        notes=(form.cleaned_data["note"] or f"Created from inventory transaction #{movement.pk}")[:240],
                        created_by=request.user,
                    )
        if not form.errors:
            messages.success(request, f"Stock updated for {item.name}.")
            return redirect("inventory_list")
    return render(request, "inventory/stock_adjustment.html", {"active_nav": "inventory", "item": item, "form": form})


@tenant_required
@require_POST
def inventory_discard(request, pk):
    item = get_object_or_404(InventoryItem, pk=pk, organization=request.user.organization)
    if item.status != InventoryItem.Status.DISCARDED:
        before = item.quantity
        with transaction.atomic():
            item.status = InventoryItem.Status.DISCARDED
            item.quantity = Decimal("0")
            item.save(update_fields=["status", "quantity", "updated_at"])
            create_transaction(
                item=item, organization=item.organization, actor=request.user,
                kind=InventoryTransaction.Kind.DISCARDED, delta=-before, after=Decimal("0"),
                note="Item archived by user",
            )
        messages.success(request, f"{item.name} was archived. Its history has been retained.")
    return redirect("inventory_list")


@tenant_required
def csv_template(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="freshtrack_inventory_template.csv"'
    writer = csv.DictWriter(response, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    writer.writerow({
        "name": "Spinach", "category": "Vegetables & Fruits", "quantity": "8", "unit": "kg",
        "expiry_date": (timezone.localdate() + timedelta(days=3)).isoformat(), "sku": "VEG-001", "barcode": "890100000001",
        "received_date": timezone.localdate().isoformat(), "reorder_level": "2", "storage_location": "Cold room A",
        "alert_days": "", "notes": "Keep chilled",
    })
    return response


@tenant_required
def inventory_import(request):
    form = CSVImportForm(request.POST or None, request.FILES or None)
    result = None
    if request.method == "POST" and form.is_valid():
        try:
            result = import_inventory_csv(form.cleaned_data["file"], organization=request.user.organization, actor=request.user)
        except ValueError as exc:
            form.add_error("file", str(exc))
        else:
            if result["imported"]:
                messages.success(request, f"Imported {result['imported']} inventory item(s).")
            if result["errors"]:
                messages.warning(request, f"{len(result['errors'])} row(s) need attention. See the import report below.")
    return render(request, "inventory/import.html", {"active_nav": "import", "form": form, "result": result, "csv_columns": CSV_COLUMNS})


@tenant_required
def activity_log(request):
    transactions = InventoryTransaction.objects.filter(organization=request.user.organization).select_related("item", "actor")
    query = request.GET.get("q", "").strip()
    if query:
        transactions = transactions.filter(Q(item__name__icontains=query) | Q(note__icontains=query) | Q(actor__username__icontains=query))
    from django.core.paginator import Paginator
    page_obj = Paginator(transactions, 25).get_page(request.GET.get("page"))
    return render(request, "inventory/activity.html", {"active_nav": "activity", "page_obj": page_obj, "transactions": page_obj.object_list, "q": query})


@tenant_required
def categories(request):
    organization = request.user.organization
    categories = FoodCategory.objects.annotate(
        item_count=Count("inventory_items", filter=Q(inventory_items__organization=organization) & ~Q(inventory_items__status=InventoryItem.Status.DISCARDED)),
        total_quantity=Sum("inventory_items__quantity", filter=Q(inventory_items__organization=organization) & ~Q(inventory_items__status=InventoryItem.Status.DISCARDED)),
    )
    return render(request, "inventory/categories.html", {"active_nav": "categories", "categories": categories})


@tenant_required
def integrations(request):
    organization = request.user.organization
    form = APIKeyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        key, raw_key = OrganizationAPIKey.issue(organization=organization, user=request.user, name=form.cleaned_data["name"].strip())
        request.session["freshtrack_new_api_key"] = raw_key
        messages.success(request, "API key generated. Copy it now; the full key will not be shown again.")
        return redirect("integrations")
    new_key = request.session.pop("freshtrack_new_api_key", None)
    keys = OrganizationAPIKey.objects.filter(organization=organization)
    return render(request, "inventory/integrations.html", {"active_nav": "integrations", "form": form, "keys": keys, "new_key": new_key})


@tenant_required
@require_POST
def revoke_api_key(request, pk):
    key = get_object_or_404(OrganizationAPIKey, pk=pk, organization=request.user.organization)
    key.revoke()
    messages.success(request, f"API key '{key.name}' has been revoked.")
    return redirect("integrations")


@tenant_required
def alert_center(request):
    organization = request.user.organization
    alerts = ExpiryAlert.objects.filter(organization=organization).select_related("item", "item__category")[:100]
    items = _active_items(organization).filter(status=InventoryItem.Status.ACTIVE, expiry_date__isnull=False).select_related("category")
    actionable = [item for item in items if item.expiry_state in {"expired", "expiring"}]
    actionable.sort(key=lambda item: item.expiry_date)
    return render(request, "inventory/alerts.html", {"active_nav": "alerts", "items": actionable, "alerts": alerts})

@tenant_required
def data_lab(request):
    """Historical transaction workspace and deterministic dataset preview."""
    organization = request.user.organization
    records = HistoricalRecord.objects.filter(organization=organization).select_related("item", "item__category", "created_by")
    stats = {
        "total": records.count(),
        "sales": records.filter(record_type=HistoricalRecord.RecordType.SALE).count(),
        "purchases": records.filter(record_type=HistoricalRecord.RecordType.PURCHASE).count(),
        "waste": records.filter(record_type=HistoricalRecord.RecordType.WASTE).count(),
        "products": records.values("item_id").distinct().count(),
        "recorded_dates": records.values("record_date").distinct().count(),
        "missing_references": records.filter(reference="").count(),
        "sales_unpriced": records.filter(record_type=HistoricalRecord.RecordType.SALE, unit_price__isnull=True).count(),
        "purchases_unpriced": records.filter(record_type=HistoricalRecord.RecordType.PURCHASE, unit_price__isnull=True).count(),
    }
    today = timezone.localdate()
    initial = {"start_date": today - timedelta(days=89), "end_date": today, "grain": "daily"}
    dataset_form = HistoricalDatasetForm(request.GET if request.GET.get("run") == "1" else None, organization=organization, initial=initial)
    dataset_rows = None
    dataset_total = 0
    dataset_generated = False
    if request.GET.get("run") == "1" and dataset_form.is_valid():
        dataset_generated = True
        cleaned = dataset_form.cleaned_data
        dataset_rows = build_historical_dataset(
            organization=organization,
            start_date=cleaned["start_date"],
            end_date=cleaned["end_date"],
            grain=cleaned["grain"],
            item_id=cleaned["item"].pk if cleaned.get("item") else None,
            fill_missing_dates=cleaned["fill_missing_dates"],
        )
        dataset_total = len(dataset_rows)
    return render(request, "inventory/data_lab.html", {
        "active_nav": "data-lab",
        "stats": stats,
        "inventory_item_count": InventoryItem.objects.filter(organization=organization).count(),
        "recent_records": records[:15],
        "dataset_form": dataset_form,
        "dataset_rows": dataset_rows[:30] if dataset_rows is not None else None,
        "dataset_generated": dataset_generated,
        "dataset_total": dataset_total,
        "dataset_preview_limit": min(dataset_total, 30),
        "query_string": request.GET.urlencode(),
    })


@tenant_required
def historical_record_create(request):
    form = HistoricalRecordForm(request.POST or None, organization=request.user.organization)
    if request.method == "POST" and form.is_valid():
        record = form.save(commit=False)
        record.organization = request.user.organization
        record.created_by = request.user
        record.source = HistoricalRecord.Source.MANUAL
        record.save()
        messages.success(request, "Historical activity record saved. Current stock was not changed.")
        return redirect("data_lab")
    return render(request, "inventory/historical_record_form.html", {
        "active_nav": "data-lab", "form": form,
        "inventory_item_count": InventoryItem.objects.filter(organization=request.user.organization).count(),
    })


@tenant_required
def historical_csv_template(request):
    response = HttpResponse(historical_csv_template_text(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="freshtrack_historical_activity_template.csv"'
    return response


@tenant_required
def historical_csv_import(request):
    form = HistoricalCSVImportForm(request.POST or None, request.FILES or None)
    result = None
    if request.method == "POST" and form.is_valid():
        try:
            result = import_historical_csv(form.cleaned_data["file"], organization=request.user.organization, actor=request.user)
        except ValueError as exc:
            form.add_error("file", str(exc))
        else:
            if result["imported"]:
                messages.success(request, f"Imported {result['imported']} historical record(s). Current stock was not changed.")
            if result["errors"]:
                messages.warning(request, f"{len(result['errors'])} row(s) need attention. Review the import report below.")
    return render(request, "inventory/historical_import.html", {
        "active_nav": "data-lab", "form": form, "result": result,
        "csv_columns": HISTORICAL_CSV_COLUMNS,
    })


@tenant_required
def historical_dataset_export(request):
    form = HistoricalDatasetForm(request.GET, organization=request.user.organization)
    if not form.is_valid():
        details = "; ".join(f"{field}: {', '.join(errors)}" for field, errors in form.errors.items())
        return HttpResponseBadRequest("Invalid dataset filters. " + details)
    cleaned = form.cleaned_data
    rows = build_historical_dataset(
        organization=request.user.organization,
        start_date=cleaned["start_date"],
        end_date=cleaned["end_date"],
        grain=cleaned["grain"],
        item_id=cleaned["item"].pk if cleaned.get("item") else None,
        fill_missing_dates=cleaned["fill_missing_dates"],
    )
    filename = f"freshtrack_{cleaned['grain']}_activity_{cleaned['start_date'].isoformat()}_{cleaned['end_date'].isoformat()}.csv"
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    fieldnames = [
        "period_start", "period_end", "item_id", "sku", "item_name", "category", "unit",
        "sales_quantity", "purchase_quantity", "waste_quantity", "sales_value", "purchase_value",
        "sales_records", "purchase_records", "waste_records", "sales_unpriced_records",
        "purchase_unpriced_records", "record_count", "observed_days", "zero_filled_days",
    ]
    writer = csv.DictWriter(response, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: (value.isoformat() if hasattr(value, "isoformat") else value) for key, value in row.items() if key in fieldnames})
    return response

