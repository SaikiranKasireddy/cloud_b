
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from boutique.models import (
    Service,
    CustomerRequest,
    Quotation,
    Order,
    Payment,
)
from boutique.services.payment_service import record_transaction


class PaymentServiceTests(TestCase):

    def setUp(self):
        service = Service.objects.create(
            name="Service Test",
            description="Payment service testing",
            starting_price=Decimal("262.50"),
        )

        customer_request = CustomerRequest.objects.create(
            customer_name="Service Test Customer",
            phone="9999999999",
            email="service-test@example.com",
            service=service,
            status="confirmed",
        )

        quotation = Quotation.objects.create(
            customer_request=customer_request,
            status="accepted",
        )

        self.order = Order.objects.create(
            customer_request=customer_request,
            quotation=quotation,
            agreed_amount=Decimal("262.50"),
        )

    def record(self, amount, transaction_type="payment", status="completed"):
        return record_transaction(
            order_id=self.order.pk,
            transaction_type=transaction_type,
            amount=amount,
            payment_method="upi",
            status=status,
        )

    def test_service_records_payment(self):
        payment = self.record("100.00")

        self.assertEqual(payment.amount, Decimal("100.00"))
        self.assertEqual(payment.status, "completed")
        self.assertEqual(Payment.objects.count(), 1)

    def test_service_rejects_overpayment(self):
        self.record("200.00")

        with self.assertRaises(ValidationError):
            self.record("100.00")

        self.assertEqual(Payment.objects.count(), 1)

    def test_service_records_valid_refund(self):
        self.record("200.00")

        refund = self.record(
            "50.00",
            transaction_type="refund",
        )

        self.assertEqual(refund.transaction_type, "refund")
        self.assertEqual(self.order.payments.count(), 2)

    def test_service_rejects_excessive_refund(self):
        self.record("100.00")

        with self.assertRaises(ValidationError):
            self.record(
                "150.00",
                transaction_type="refund",
            )

        self.assertEqual(Payment.objects.count(), 1)

    def test_service_records_pending_payment(self):
        payment = self.record("100.00", status="pending")

        self.order.refresh_from_db()

        self.assertEqual(payment.status, "pending")
        self.assertEqual(self.order.total_paid, Decimal("0.00"))

    def test_service_rejects_zero_amount(self):
        with self.assertRaises(ValidationError):
            self.record("0.00")

        self.assertEqual(Payment.objects.count(), 0)
