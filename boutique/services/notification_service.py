import logging

from django.conf import settings
from django.core.mail import EmailMessage
from boutique.services.node_red_service import queue_node_red_event

logger = logging.getLogger(__name__)

def queue_node_red_notification(*, event_type, payload):
    """
    Queue a Node-RED event without interrupting
    the main business notification workflow.
    """

    try:
        queue_node_red_event(
            event_type=event_type,
            payload=payload,
        )

        logger.info(
            "Node-RED event queued successfully: %s",
            event_type,
        )

        return True

    except Exception:
        logger.exception(
            "Could not queue Node-RED event: %s",
            event_type,
        )

        return False

def send_notification_email(*, subject, message, recipients):
    """
    Send a notification email.

    Notification failures are logged and do not interrupt
    the main business operation.
    """

    recipients = [
        email.strip()
        for email in recipients
        if email and email.strip()
    ]

    if not recipients:
        logger.warning(
            "Notification email skipped: no recipient configured."
        )
        return False

    try:
        email = EmailMessage(
            subject=subject,
            body=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=recipients,
        )

        sent_count = email.send(fail_silently=False)

        if sent_count != 1:
            logger.error(
                "Notification email was not delivered. Subject: %s",
                subject,
            )
            return False

        return True

    except Exception:
        logger.exception(
            "Notification email failed. Subject: %s",
            subject,
        )
        return False


def notify_new_customer_request(customer_request):
    """
    Notify the boutique owner when a new customer request
    has been successfully submitted.
    """

    owner_email = getattr(settings, "BUSINESS_EMAIL", "")

    if not owner_email:
        logger.warning(
            "New request notification skipped: BUSINESS_EMAIL is not configured."
        )
        return False

    service_name = (
        customer_request.service.name
        if customer_request.service_id
        else "Not specified"
    )

    subject = (
        f"New Customer Request #{customer_request.pk} - Cloud Boutique"
    )

    message = f"""
A new customer request has been submitted.

Request ID: {customer_request.pk}
Customer Name: {customer_request.customer_name}
Phone: {customer_request.phone}
Email: {customer_request.email or "Not provided"}
Service: {service_name}

Please log in to the Cloud Boutique owner dashboard
to review this request.
"""

    return send_notification_email(
        subject=subject,
        message=message,
        recipients=[owner_email],
    )

def notify_quotation_decision(
    quotation,
    decision,
    order_number="",
):
    """
    Notify the boutique owner when a customer accepts
    or rejects a quotation.
    """

    owner_email = getattr(settings, "BUSINESS_EMAIL", "")

    service_name = (
        customer_request.service.name
        if customer_request.service_id
        else "Not specified"
    )

    queue_node_red_notification(
        event_type="customer.request.created",
        payload={
            "request_id": customer_request.pk,
            "customer_name": customer_request.customer_name,
            "phone": customer_request.phone,
            "email": customer_request.email or "",
            "service": service_name,
        },
    )

    if not owner_email:
        logger.warning(
            "Quotation decision notification skipped: "
            "BUSINESS_EMAIL is not configured."
        )
        return False

    if decision not in ("accepted", "rejected"):
        logger.warning(
            "Invalid quotation decision notification: %s",
            decision,
        )
        return False

        owner_email = getattr(settings, "BUSINESS_EMAIL", "")

    if decision not in ("accepted", "rejected"):
        logger.warning(
            "Invalid quotation decision notification: %s",
            decision,
        )
        return False

    customer_request = quotation.customer_request

    service_name = (
        customer_request.service.name
        if customer_request.service_id
        else "Not specified"
    )

    queue_node_red_notification(
        event_type="quotation.customer_decision",
        payload={
            "quotation_id": quotation.pk,
            "request_id": customer_request.pk,
            "decision": decision,
            "order_number": order_number or "",
            "customer_name": customer_request.customer_name,
            "phone": customer_request.phone,
            "service": service_name,
        },
    )

    if not owner_email:
        logger.warning(
            "Quotation decision notification skipped: "
            "BUSINESS_EMAIL is not configured."
        )
        return False


    if decision == "accepted":
        subject = (
            f"Quotation Accepted - "
            f"{customer_request.customer_name}"
        )

        order_details = (
            f"Order Number: {order_number}"
            if order_number
            else "Order: Created"
        )

        message = f"""
A customer has accepted a quotation.

Quotation ID: {quotation.pk}
Customer: {customer_request.customer_name}
Phone: {customer_request.phone}
Service: {service_name}
{order_details}

Please review the order in the Cloud Boutique dashboard.
"""

    else:
        subject = (
            f"Quotation Rejected - "
            f"{customer_request.customer_name}"
        )

        message = f"""
A customer has rejected a quotation.

Quotation ID: {quotation.pk}
Customer: {customer_request.customer_name}
Phone: {customer_request.phone}
Service: {service_name}

Please review the quotation in the Cloud Boutique dashboard.
"""

    return send_notification_email(
        subject=subject,
        message=message,
        recipients=[owner_email],
    )

def notify_order_status_change(order, old_status, new_status):
    """
    Notify the customer when an existing order changes status.
    """

    customer_request = order.customer_request
    customer_email = customer_request.email

    service_name = (
        customer_request.service.name
        if customer_request.service_id
        else "Not specified"
    )

    queue_node_red_notification(
        event_type="order.status.changed",
        payload={
            "order_id": order.pk,
            "order_number": order.order_number,
            "old_status": old_status,
            "new_status": new_status,
            "customer_name": customer_request.customer_name,
            "phone": customer_request.phone,
            "service": service_name,
        },
    )

    if not customer_email:
        logger.warning(
            "Order status notification skipped: "
            "customer email is not configured. Order ID: %s",
            order.pk,
        )
        return False

    

    status_choices = dict(
        order._meta.get_field("status").choices
    )

    old_status_label = status_choices.get(
        old_status, old_status
    )
    new_status_label = status_choices.get(
        new_status, new_status
    )

    if new_status == "ready":
        subject = (
            f"Your Order Is Ready - {order.order_number}"
        )
        message = f"""
Hello {customer_request.customer_name},

Good news! Your boutique order is ready.

Order Number: {order.order_number}
Service: {service_name}
Previous Status: {old_status_label}
Current Status: {new_status_label}

Please contact Cloud Boutique to arrange collection
or delivery.

Thank you for choosing Cloud Boutique.
"""
    else:
        subject = (
            f"Order Status Updated - {order.order_number}"
        )
        message = f"""
Hello {customer_request.customer_name},

Your boutique order status has been updated.

Order Number: {order.order_number}
Service: {service_name}
Previous Status: {old_status_label}
Current Status: {new_status_label}

Thank you for choosing Cloud Boutique.
"""

    return send_notification_email(
        subject=subject,
        message=message,
        recipients=[customer_email],
    )

def notify_payment_recorded(payment):
    """
    Notify the customer and boutique owner when a payment
    or refund has been successfully recorded.

    Only completed transactions generate notifications.
    Internal notes are never included.
    """

    if payment.status != "completed":
        logger.info(
            "Payment notification skipped: transaction is not completed. "
            "Payment ID: %s",
            payment.pk,
        )
        return False

    order = payment.order
    customer_request = order.customer_request

    customer_email = customer_request.email
    owner_email = getattr(settings, "BUSINESS_EMAIL", "")

    transaction_type = payment.get_transaction_type_display()
    payment_method = payment.get_payment_method_display()

    amount = (
        f"{settings.CURRENCY_SYMBOL}"
        f"{payment.amount:,.2f}"
    )

    transaction_date = payment.payment_date.strftime(
        "%d %b %Y, %I:%M %p"
    )

    customer_name = customer_request.customer_name

    if payment.transaction_type == "refund":
        customer_subject = (
            f"Refund Processed - {order.order_number}"
        )
        owner_subject = (
            f"Refund Recorded - {order.order_number}"
        )
    else:
        customer_subject = (
            f"Payment Received - {order.order_number}"
        )
        owner_subject = (
            f"Payment Recorded - {order.order_number}"
        )

    message = f"""
Transaction successfully recorded.

Customer: {customer_name}
Order Number: {order.order_number}
Transaction Type: {transaction_type}
Amount: {amount}
Payment Method: {payment_method}
Transaction Date: {transaction_date}
Reference: {payment.transaction_reference or "Not provided"}

Thank you,
Cloud Boutique
"""

    customer_sent = send_notification_email(
        subject=customer_subject,
        message=message,
        recipients=[customer_email],
    )

    owner_sent = send_notification_email(
        subject=owner_subject,
        message=message,
        recipients=[owner_email],
    )

    return customer_sent or owner_sent