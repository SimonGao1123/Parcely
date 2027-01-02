import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from messaging.outbox import send_queued
from messaging.services import queue_due_campaigns

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Queue scheduled mass emails that are due, then send everything queued."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Keep running, checking every 5 seconds.")

    def handle(self, *args, **options):
        while True:
            try:
                queue_due_campaigns()
                sent = send_queued()
                if sent:
                    self.stdout.write(f"Handled {sent} email(s)")
            except Exception:
                # Left to propagate when run once, so cron reports it.
                if not options["loop"]:
                    raise
                logger.exception("Email pass failed")
            if not options["loop"]:
                return
            close_old_connections()
            time.sleep(5)
