
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from boutique.models import Order, Payment
from django.utils import timezone

from boutique.services.notification_service import (
    notify_payment_recorded,
)

@transaction.atomic
def record_transaction(
    *,
    order_id,
    transaction_type,
    amount,
    payment_method="upi",
    status="completed",
    transaction_reference="",
    payment_date=None,
    notes="",
):
    """
    Create a payment or refund through one controlled entry point.

    Completed payments and refunds are validated against the
    order's current completed transactions.
    """

    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({
            "amount": "Enter a valid transaction amount."
        })

    # Lock the order row on databases that support row-level locking.
    order = Order.objects.select_for_update().get(pk=order_id)

    payment = Payment(
        order=order,
        transaction_type=transaction_type,
        amount=amount,
        payment_method=payment_method,
        status=status,
        transaction_reference=transaction_reference,
        payment_date=payment_date or timezone.now(),
        notes=notes,
    )

    # Runs field validation and Payment.clean().
    payment.full_clean()

    payment.save()

    # Notify only after a completed transaction is committed.
    if payment.status == "completed":
        transaction.on_commit(
            lambda payment_id=payment.pk:
                notify_payment_recorded(
                    Payment.objects.select_related(
                        "order",
                        "order__customer_request",
                    ).get(pk=payment_id)
                )
        )

    return payment