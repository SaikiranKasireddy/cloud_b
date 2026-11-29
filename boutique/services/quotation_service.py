"""Quotation delivery and customer-response logic.

Views and admin actions stay thin and call these functions.
"""
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from boutique.models import CustomerRequest, Quotation, Order
from django.db import IntegrityError
from boutique.pdf_utils import generate_quotation_pdf
from boutique.services.business_info import get_business_info
from boutique.services.notification_service import (
    notify_quotation_decision,
)

logger = logging.getLogger(__name__)

# Statuses in which the owner has approved the quotation and the customer
# link works.
DELIVERABLE_STATUSES = ("approved", "sent")
RESPONDABLE_STATUSES = ("sent",)
MAX_COMMENT_LENGTH = 1000


class QuotationError(Exception):
    """Base class; the message is safe to show to staff."""


class QuotationDeliveryError(QuotationError):
    pass


class AlreadyRespondedError(QuotationError):
    pass


class QuotationExpiredError(QuotationError):
    pass


class InvalidDecisionError(QuotationError):
    pass


class SupersededQuotationError(QuotationError):
    pass


class InvalidOrderStateError(QuotationError):
    pass


def build_customer_url(quotation):
    path = reverse("customer_quotation", kwargs={"token": quotation.customer_access_token})
    return f"{settings.SITE_BASE_URL}{path}"


def _build_email(quotation, pdf_bytes):
    business = get_business_info()
    customer = quotation.customer_request
    link = build_customer_url(quotation)

    lines = [
        f"Dear {customer.customer_name},",
        "",
        f"Thank you for your enquiry. Your quotation {quotation.display_number} "
        f"for {customer.service.name} is ready.",
        f"Total: {business['currency']}{quotation.total_amount:,.2f}",
        "",
        "You can review it, download the PDF, and accept or reject it here:",
        link,
        "",
        f"This quotation is valid for {quotation.validity_days} days.",
        "",
        f"Regards,\n{business['name']}",
    ]
    email = EmailMessage(
        subject=f"Your quotation {quotation.display_number} from {business['name']}",
        body="\n".join(lines),
        to=[customer.email],
    )
    email.attach(f"quotation-{quotation.display_number}.pdf", pdf_bytes, "application/pdf")
    return email


def send_quotation(quotation_id):
    """Email an approved quotation to the customer.

    The status only changes to 'sent' AFTER the email was handed off
    successfully. On failure the quotation is untouched (apart from a note
    of the error) and QuotationDeliveryError is raised.
    """
    quotation = (
        Quotation.objects.select_related("customer_request__service")
        .prefetch_related("items")
        .get(pk=quotation_id)
    )

    if quotation.status not in DELIVERABLE_STATUSES:
        raise QuotationDeliveryError(
            "Only owner-approved quotations can be sent to the customer."
        )
    if not quotation.customer_request.email:
        raise QuotationDeliveryError("The customer has no email address.")
    if not quotation.items.exists() or quotation.total_amount <= 0:
        raise QuotationDeliveryError("The quotation has no priced items.")

    try:
        pdf_bytes = generate_quotation_pdf(quotation)
        email = _build_email(quotation, pdf_bytes)
        sent_count = email.send(fail_silently=False)
        if sent_count != 1:
            raise RuntimeError("The mail backend did not accept the message.")
    except Exception as exc:  # network, SMTP auth, PDF problems, ...
        logger.exception("Sending quotation %s failed", quotation.pk)
        Quotation.objects.filter(pk=quotation.pk).update(
            last_delivery_error=f"{type(exc).__name__}: {exc}"[:500]
        )
        raise QuotationDeliveryError(
            "The email could not be sent. The quotation was not changed; "
            "check the error shown on the quotation and try again."
        ) from exc

    now = timezone.now()
    with transaction.atomic():
        # First successful send: approved -> sent, stamp sent_at (validity
        # starts here). A re-send leaves status and sent_at as they were.
        Quotation.objects.filter(pk=quotation.pk, status="approved").update(
            status="sent", sent_at=now
        )
        Quotation.objects.filter(pk=quotation.pk).update(last_delivery_error="")
        customer = quotation.customer_request
        if customer.status in ("submitted", "review"):
            customer.status = "quoted"
            customer.save(update_fields=["status"])

    quotation.refresh_from_db()
    return quotation





def record_customer_response(token, decision, comment=""):
    """
    Record the customer's accept/reject decision exactly once.

    On acceptance:
    - Accept the quotation.
    - Confirm the customer request.
    - Create one formal order.

    All database changes happen within one transaction.
    """

    if decision not in ("accepted", "rejected"):
        raise InvalidDecisionError("Invalid response.")

    comment = (comment or "").strip()[:MAX_COMMENT_LENGTH]
    now = timezone.now()
    expired = False
    created_order = None

    with transaction.atomic():

        quotation = (
            Quotation.objects
            .select_for_update()
            .select_related("customer_request")
            .get(customer_access_token=token)
        )

        if quotation.status != "sent":
            raise AlreadyRespondedError(
                "This quotation has already been responded to "
                "or is unavailable."
            )

        # A newer customer-visible quotation takes precedence.
        newer_quotation_exists = Quotation.objects.filter(
            customer_request_id=quotation.customer_request_id,
            version__gt=quotation.version,
        ).exclude(
            status__in=("draft", "pending_approval")
        ).exists()

        if newer_quotation_exists:
            raise SupersededQuotationError(
                "This quotation has been superseded. "
                "Please contact the boutique for the latest quotation."
            )

        customer_request = (
            CustomerRequest.objects
            .select_for_update()
            .get(pk=quotation.customer_request_id)
        )

        if customer_request.status != "quoted":
            raise InvalidOrderStateError(
                "This customer request is not awaiting a quotation decision."
            )

        if quotation.is_expired:

            updated = Quotation.objects.filter(
                pk=quotation.pk,
                status="sent",
            ).update(status="expired")

            if updated != 1:
                raise AlreadyRespondedError(
                    "This quotation is no longer available."
                )

            expired = True

        else:

            # Only accepted quotations create orders.
            if decision == "accepted":

                if not quotation.items.exists() or quotation.total_amount <= 0:
                    raise InvalidOrderStateError(
                        "This quotation has no valid priced items. "
                        "Please contact the boutique owner."
                    )

                # Application-level duplicate check.
                existing_order = (
                    Order.objects.filter(
                        customer_request_id=customer_request.pk
                    ).exists()
                    or Order.objects.filter(
                        quotation_id=quotation.pk
                    ).exists()
                )

                if existing_order:
                    raise InvalidOrderStateError(
                        "An order already exists for this request "
                        "or quotation."
                    )

            # Record the customer's decision.
            updated = Quotation.objects.filter(
                pk=quotation.pk,
                status="sent",
            ).update(
                status=decision,
                customer_decision_notes=comment,
                customer_responded_at=now,
            )

            if updated != 1:
                raise AlreadyRespondedError(
                    "This quotation has already been responded to."
                )

            if decision == "accepted":

                request_updated = CustomerRequest.objects.filter(
                    pk=customer_request.pk,
                    status="quoted",
                ).update(
                    status="confirmed"
                )

                if request_updated != 1:
                    raise InvalidOrderStateError(
                        "The customer request could not be confirmed. "
                        "Please contact the boutique owner."
                    )

                # Create the formal order inside the same transaction.
                try:
                    with transaction.atomic():
                        created_order = Order.objects.create(
                            customer_request=customer_request,
                            quotation=quotation,
                            status="confirmed",
                            priority="normal",
                            agreed_amount=quotation.total_amount,
                            expected_delivery_date=(
                                customer_request.expected_completion_date
                            ),
                        )

                except IntegrityError as exc:

                    duplicate_exists = (
                        Order.objects.filter(
                            customer_request_id=customer_request.pk
                        ).exists()
                        or Order.objects.filter(
                            quotation_id=quotation.pk
                        ).exists()
                    )

                    if duplicate_exists:
                        raise InvalidOrderStateError(
                            "An order already exists for this request "
                            "or quotation."
                        ) from exc

                    raise InvalidOrderStateError(
                        "The order could not be created because of a "
                        "database constraint. No changes were saved."
                    ) from exc
                            
            notification_order_number = (
                created_order.order_number
                if created_order else ""
            )

            transaction.on_commit(
                lambda q=quotation,
                    d=decision,
                    n=notification_order_number:
                    notify_quotation_decision(q, d, n)
            )

    if expired:
        raise QuotationExpiredError(
            "This quotation has expired."
        )
    

    quotation.refresh_from_db()
    return quotation
