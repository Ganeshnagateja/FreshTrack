"""Generate saved forecast/risk/reorder runs for eligible products.

Examples:
  python manage.py run_forecasts --organization-id 1 --horizon 14 --assume-missing-zero
  python manage.py run_forecasts --organization-slug green-basket --max-items 25

Schedule this command with Windows Task Scheduler, cron, or a dedicated scheduler.
It does not place orders or modify on-hand inventory.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef

from apps.accounts.models import Organization
from apps.inventory.ai_services import MLServiceError, run_item_analysis
from apps.inventory.models import HistoricalRecord, InventoryItem


class Command(BaseCommand):
    help = "Generate and persist forecasts, waste-risk assessments, and reorder recommendations."

    def add_arguments(self, parser):
        parser.add_argument("--organization-id", type=int, help="Restrict the batch to one workspace database ID.")
        parser.add_argument("--organization-slug", help="Restrict the batch to one workspace slug.")
        parser.add_argument("--item-id", type=int, help="Run one inventory item only.")
        parser.add_argument("--horizon", type=int, choices=(7, 14, 28), default=14)
        parser.add_argument("--model", choices=("auto", "lagged_gradient_boosting", "seasonal_naive", "prophet", "lstm"), default="auto")
        parser.add_argument("--assume-missing-zero", action="store_true", help="Explicitly treat missing sales dates as zero; only use when source completeness is confirmed.")
        parser.add_argument("--max-items", type=int, default=100, help="Safety cap on one batch (1–1000).")

    def handle(self, *args, **options):
        org_id, org_slug = options.get("organization_id"), options.get("organization_slug")
        if org_id and org_slug:
            raise CommandError("Choose either --organization-id or --organization-slug, not both.")
        if not 1 <= options["max_items"] <= 1000:
            raise CommandError("--max-items must be between 1 and 1000.")

        organizations = Organization.objects.all().order_by("pk")
        if org_id:
            organizations = organizations.filter(pk=org_id)
            if not organizations.exists():
                raise CommandError(f"Workspace ID {org_id} does not exist.")
        elif org_slug:
            organizations = organizations.filter(slug=org_slug)
            if not organizations.exists():
                raise CommandError(f"Workspace slug '{org_slug}' does not exist.")

        run_count = 0
        failure_count = 0
        skip_count = 0
        processed = 0
        stop = False
        for organization in organizations:
            eligible_records = HistoricalRecord.objects.filter(
                organization=organization,
                item_id=OuterRef("pk"),
                record_type=HistoricalRecord.RecordType.SALE,
            )
            items = InventoryItem.objects.filter(
                organization=organization,
                status__in=(InventoryItem.Status.ACTIVE, InventoryItem.Status.DEPLETED),
            ).annotate(has_sales_history=Exists(eligible_records)).filter(has_sales_history=True).select_related("category").order_by("pk")
            if options.get("item_id"):
                items = items.filter(pk=options["item_id"])
            for item in items[: max(0, options["max_items"] - processed)]:
                processed += 1
                try:
                    run = run_item_analysis(
                        organization=organization,
                        item=item,
                        actor=None,
                        horizon_days=options["horizon"],
                        model=options["model"],
                        assume_missing_zero=options["assume_missing_zero"],
                    )
                except MLServiceError as exc:
                    skip_count += 1
                    self.stdout.write(self.style.WARNING(f"SKIP {organization.slug} / {item.name}: {exc}"))
                except Exception as exc:  # Continue a batch after one unexpected item failure; emit the item and error.
                    failure_count += 1
                    self.stderr.write(self.style.ERROR(f"FAIL {organization.slug} / {item.name}: {type(exc).__name__}: {exc}"))
                else:
                    run_count += 1
                    self.stdout.write(self.style.SUCCESS(
                        f"OK {organization.slug} / {item.name}: run={run.pk}, model={run.model_name}, horizon={run.horizon_days}d"
                    ))
                if processed >= options["max_items"]:
                    stop = True
                    break
            if stop:
                break

        self.stdout.write("")
        self.stdout.write(f"Batch finished: processed={processed}, saved_runs={run_count}, skipped_for_data_or_service={skip_count}, unexpected_failures={failure_count}.")
        if processed == 0:
            self.stdout.write(self.style.WARNING("No eligible products with historical sales were found. Import enough dated sales records first."))
        if failure_count:
            raise CommandError(f"Batch completed with {failure_count} unexpected failure(s); review the errors above.")
