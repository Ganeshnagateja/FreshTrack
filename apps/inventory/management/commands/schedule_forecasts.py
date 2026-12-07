"""Run a daily forecast batch at a configured local time until the process stops.

The Docker Compose scheduler service runs this command in a separate process.
For a one-off run, use ``python manage.py run_forecasts`` instead.
"""
from __future__ import annotations

import time
from datetime import timedelta

from django.core.management import BaseCommand, call_command, CommandError
from django.utils import timezone


class Command(BaseCommand):
    help = "Schedule one forecast batch every day (default 03:15 in Django's configured timezone)."

    def add_arguments(self, parser):
        parser.add_argument("--hour", type=int, default=3)
        parser.add_argument("--minute", type=int, default=15)
        parser.add_argument("--horizon", type=int, choices=(7, 14, 28), default=14)
        parser.add_argument("--model", choices=("auto", "lagged_gradient_boosting", "seasonal_naive", "prophet", "lstm"), default="auto")
        parser.add_argument("--max-items", type=int, default=100)
        parser.add_argument("--run-on-startup", action="store_true", help="Run once immediately, then continue the daily schedule.")
        parser.add_argument("--assume-missing-zero", action="store_true", help="Use only if the source exports are known to be complete; otherwise missing days are skipped safely.")

    def handle(self, *args, **options):
        if not 0 <= options["hour"] <= 23 or not 0 <= options["minute"] <= 59:
            raise CommandError("--hour must be 0–23 and --minute must be 0–59.")
        if not 1 <= options["max_items"] <= 1000:
            raise CommandError("--max-items must be between 1 and 1000.")

        if options["run_on_startup"]:
            self._run_batch(options)

        while True:
            now = timezone.localtime(timezone.now())
            scheduled = now.replace(hour=options["hour"], minute=options["minute"], second=0, microsecond=0)
            if scheduled <= now:
                scheduled += timedelta(days=1)
            seconds_until = max(1, (scheduled - now).total_seconds())
            self.stdout.write(
                f"Next FreshTrack batch: {timezone.localtime(scheduled).isoformat()} "
                f"({timezone.get_current_timezone_name()}); waiting {int(seconds_until)} seconds."
            )
            self.stdout.flush()
            time.sleep(seconds_until)
            self._run_batch(options)

    def _run_batch(self, options):
        started = timezone.localtime(timezone.now()).isoformat()
        self.stdout.write(self.style.NOTICE(f"Starting scheduled forecast batch at {started}"))
        kwargs = {
            "horizon": options["horizon"],
            "model": options["model"],
            "max_items": options["max_items"],
            "assume_missing_zero": options["assume_missing_zero"],
        }
        try:
            call_command("run_forecasts", **kwargs)
        except CommandError as exc:
            # A bad/missing data series should not kill the long-running scheduler;
            # the underlying command has already logged per-item results.
            self.stderr.write(self.style.ERROR(f"Forecast batch returned an error: {exc}"))
        self.stdout.write(self.style.NOTICE("Forecast batch ended."))
