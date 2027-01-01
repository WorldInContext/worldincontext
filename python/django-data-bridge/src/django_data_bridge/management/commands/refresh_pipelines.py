import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils.autoreload import run_with_reloader

from django_data_bridge.alerts import send_alerts
from django_data_bridge.schedule import refresh

logger = logging.getLogger(__name__)
#: In seconds. It also gives the worker some time after a start, before saying that it has stopped.
_BETWEEN_ALERTS = 3600


class Command(BaseCommand):
    help = "Hand the pipelines that are due to the task worker, once or every few minutes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--every", type=float, metavar="MINUTES", help="Keep running, and check this often."
        )

    def handle(self, every, **options):
        if every is None:
            self._refresh()
            self._alert()
        elif settings.DEBUG:
            run_with_reloader(self._watch, every)
        else:
            self._watch(every)

    def _refresh(self):
        batch = refresh()
        if batch is None:
            self.stdout.write("Nothing to start.")
            return
        codes = batch.runs.filter(is_requested=True).order_by("pk")
        names = ", ".join(codes.values_list("pipeline__code", flat=True))
        self.stdout.write(f"Requested: {names}")

    def _alert(self):
        try:
            if send_alerts():
                self.stdout.write("Alert sent.")
        except Exception:  # Such as the mail server being closed: try again next time.
            logger.exception("Could not send the alerts")

    def _watch(self, every):
        next_alerts = time.monotonic() + _BETWEEN_ALERTS
        while True:
            close_old_connections()
            try:
                self._refresh()
            except Exception:  # Such as the database restarting: try again next time.
                logger.exception("Could not check the pipelines")
            if time.monotonic() >= next_alerts:
                self._alert()
                next_alerts = time.monotonic() + _BETWEEN_ALERTS
            close_old_connections()
            time.sleep(every * 60)
