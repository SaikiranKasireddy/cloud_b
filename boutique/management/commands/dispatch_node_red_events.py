
import logging

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from boutique.models import IntegrationEvent
from boutique.services.node_red_service import (
    deliver_node_red_event,
    recover_stale_node_red_events,
)


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Deliver pending Cloud Boutique events to Node-RED."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=20,
            help="Maximum number of events to process.",
        )

    def handle(self, *args, **options):
        limit = options["limit"]

        if limit < 1 or limit > 500:
            self.stderr.write(
                self.style.ERROR(
                    "Limit must be between 1 and 500."
                )
            )
            return

        # Recover events abandoned by interrupted workers.
        recovered, permanently_failed = (
            recover_stale_node_red_events()
        )

        if recovered or permanently_failed:
            self.stdout.write(
                f"Recovered: {recovered}, "
                f"Marked failed: {permanently_failed}"
            )

        now = timezone.now()

        due_events = list(
            IntegrationEvent.objects.filter(
                status="pending",
                attempts__lt=5,
            ).filter(
                Q(next_retry_at__isnull=True)
                | Q(next_retry_at__lte=now)
            ).order_by(
                "created_at"
            ).values_list(
                "event_id",
                flat=True,
            )[:limit]
        )

        delivered = 0
        not_delivered = 0

        for event_id in due_events:
            try:
                if deliver_node_red_event(event_id):
                    delivered += 1
                else:
                    not_delivered += 1

            except Exception:
                not_delivered += 1
                logger.exception(
                    "Unexpected dispatcher error for event %s",
                    event_id,
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Dispatcher finished. "
                f"Processed: {len(due_events)}, "
                f"Delivered: {delivered}, "
                f"Not delivered: {not_delivered}"
            )
        )
