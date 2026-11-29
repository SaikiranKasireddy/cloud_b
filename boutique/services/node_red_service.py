
import json
import logging
import uuid

from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from boutique.models import IntegrationEvent


logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
BASE_RETRY_MINUTES = 5


def queue_node_red_event(*, event_type, payload):
    """
    Save an event permanently before attempting external delivery.
    """

    if not isinstance(event_type, str) or not event_type.strip():
        raise ValueError("A valid event type is required.")

    if not isinstance(payload, dict):
        raise ValueError("Event payload must be a dictionary.")

    # Ensure the payload can be stored and transmitted as JSON.
    json.dumps(payload)

    return IntegrationEvent.objects.create(
        event_id=uuid.uuid4(),
        event_type=event_type.strip(),
        payload=payload,
        status="pending",
    )



def _transmit_event(event):
    """
    Transmit one existing event using its permanent event ID.

    Confirm that Node-RED acknowledges the exact event.
    Duplicate acknowledgements are also valid because the
    event may have been accepted during an earlier attempt.
    """

    webhook_url = settings.NODE_RED_WEBHOOK_URL
    webhook_secret = settings.NODE_RED_WEBHOOK_SECRET

    if not webhook_url or not webhook_secret:
        raise RuntimeError("Node-RED configuration is missing.")

    event_data = {
        "event_id": str(event.event_id),
        "event_type": event.event_type,
        "source": "cloud-boutique",
        "occurred_at": event.created_at.isoformat(),
        "data": event.payload,
    }

    body = json.dumps(event_data).encode("utf-8")

    request = Request(
        webhook_url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Cloud-Boutique-Token": webhook_secret,
        },
        method="POST",
    )

    with urlopen(request, timeout=10) as response:

        if not 200 <= response.status < 300:
            raise RuntimeError(
                f"Node-RED returned HTTP {response.status}."
            )

        response_body = response.read()

        try:
            acknowledgement = json.loads(
                response_body.decode("utf-8")
            )
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                "Node-RED returned an invalid JSON acknowledgement."
            ) from exc

        if not isinstance(acknowledgement, dict):
            raise RuntimeError(
                "Node-RED acknowledgement must be a JSON object."
            )

        if (
            acknowledgement.get("ok") is not True
            or acknowledgement.get("accepted") is not True
            or acknowledgement.get("event_id") != str(event.event_id)
            or acknowledgement.get("event_type") != event.event_type
        ):
            raise RuntimeError(
                "Node-RED acknowledgement does not match the "
                "submitted event."
            )

        return response.status



def deliver_node_red_event(event_id):
    """
    Attempt delivery of one saved event.

    A failed delivery remains pending with a scheduled retry.
    After MAX_ATTEMPTS it becomes permanently failed.
    """

    now = timezone.now()

    # Claim the event so another worker cannot process it
    # simultaneously.
    with transaction.atomic():

        event = IntegrationEvent.objects.filter(
            event_id=event_id,
            status="pending",
            attempts__lt=MAX_ATTEMPTS,
        ).first()

        if event is None:
            return False

        if (
            event.next_retry_at
            and event.next_retry_at > now
        ):
            return False

        claimed = IntegrationEvent.objects.filter(
            pk=event.pk,
            status="pending",
        ).update(
            status="processing",
            attempts=F("attempts") + 1,
            updated_at=now,
        )

        if claimed != 1:
            return False

    event.refresh_from_db()

    try:
        status_code = _transmit_event(event)

        IntegrationEvent.objects.filter(pk=event.pk).update(
            status="delivered",
            delivered_at=timezone.now(),
            next_retry_at=None,
            last_error="",
        )

        logger.info(
            "Node-RED event delivered: type=%s id=%s status=%s",
            event.event_type,
            event.event_id,
            status_code,
        )

        return True

    except Exception as exc:

        error_message = str(exc)[:2000]

        if event.attempts >= MAX_ATTEMPTS:
            new_status = "failed"
            retry_at = None
        else:
            new_status = "pending"

            delay_minutes = (
                BASE_RETRY_MINUTES * (2 ** (event.attempts - 1))
            )

            retry_at = timezone.now() + timedelta(
                minutes=delay_minutes
            )

        IntegrationEvent.objects.filter(pk=event.pk).update(
            status=new_status,
            next_retry_at=retry_at,
            last_error=error_message,
        )

        logger.error(
            "Node-RED delivery failed: type=%s id=%s "
            "attempt=%s status=%s error=%s",
            event.event_type,
            event.event_id,
            event.attempts,
            new_status,
            error_message,
        )

        return False


def send_node_red_event(*, event_type, payload):
    """
    Backward-compatible helper for immediate integration tests.

    Saves the event first, then attempts delivery.
    """

    event = queue_node_red_event(
        event_type=event_type,
        payload=payload,
    )

    return deliver_node_red_event(event.event_id)
def recover_stale_node_red_events(*, stale_after_minutes=5):
    """
    Recover events left in processing after an interrupted worker.
    """

    now = timezone.now()
    cutoff = now - timedelta(minutes=stale_after_minutes)

    stale_events = IntegrationEvent.objects.filter(
        status="processing",
        updated_at__lte=cutoff,
    )

    # Events that have exhausted their retry allowance
    # must not be returned to pending.
    permanently_failed = stale_events.filter(
        attempts__gte=MAX_ATTEMPTS,
    ).update(
        status="failed",
        next_retry_at=None,
        last_error=(
            "Delivery interrupted; maximum retry attempts reached."
        ),
        updated_at=now,
    )

    # Events that still have attempts remaining can be retried.
    recovered = stale_events.filter(
        attempts__lt=MAX_ATTEMPTS,
    ).update(
        status="pending",
        next_retry_at=now,
        last_error=(
            "Previous delivery was interrupted. "
            "Event recovered for retry."
        ),
        updated_at=now,
    )

    return recovered, permanently_failed