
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


class PaymentTestBase(TestCase):

    def setUp(self):
        self.service = Service.objects.create(
            name="Payment Test Service",
            description="Payment testing",
            starting_price=Decimal("262.50"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Test Customer",
            phone="9999999999",
            email="paymenttest@example.com",
            service=self.service,
            status="confirmed",
        )

        self.quotation = Quotation.objects.create(
            customer_request=self.customer_request,
            status="accepted",
        )

        self.order = Order.objects.create(
            customer_request=self.customer_request,
            quotation=self.quotation,
            agreed_amount=Decimal("262.50"),
        )

    def create_payment(
        self,
        amount,
        transaction_type="payment",
        status="completed",
    ):
        payment = Payment(
            order=self.order,
            transaction_type=transaction_type,
            amount=Decimal(str(amount)),
            payment_method="upi",
            status=status,
        )

        # Explicitly run model validation before saving.
        payment.full_clean()
        payment.save()

        return payment


class PaymentCalculationTests(PaymentTestBase):

    def test_partial_payment(self):
        self.create_payment("100.00")

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.total_paid,
            Decimal("100.00"),
        )
        self.assertEqual(
            self.order.balance_due,
            Decimal("162.50"),
        )
        self.assertEqual(
            self.order.payment_status,
            "Partially Paid",
        )

    def test_full_payment(self):
        self.create_payment("262.50")

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.total_paid,
            Decimal("262.50"),
        )
        self.assertEqual(
            self.order.balance_due,
            Decimal("0.00"),
        )
        self.assertEqual(
            self.order.payment_status,
            "Paid",
        )

    def test_multiple_partial_payments(self):
        self.create_payment("100.00")
        self.create_payment("100.00")
        self.create_payment("62.50")

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.total_paid,
            Decimal("262.50"),
        )
        self.assertEqual(
            self.order.balance_due,
            Decimal("0.00"),
        )
        self.assertEqual(
            self.order.payment_status,
            "Paid",
        )


class PaymentValidationTests(PaymentTestBase):

    def test_overpayment_rejected(self):
        self.create_payment("200.00")

        with self.assertRaises(ValidationError):
            self.create_payment("100.00")

    def test_refund_exceeding_collected_amount_rejected(self):
        self.create_payment("100.00")

        with self.assertRaises(ValidationError):
            self.create_payment(
                "150.00",
                transaction_type="refund",
            )

    def test_valid_refund_updates_balance(self):
        self.create_payment("262.50")

        self.create_payment(
            "50.00",
            transaction_type="refund",
        )

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.total_paid,
            Decimal("262.50"),
        )
        self.assertEqual(
            self.order.total_refunded,
            Decimal("50.00"),
        )
        self.assertEqual(
            self.order.net_paid,
            Decimal("212.50"),
        )
        self.assertEqual(
            self.order.balance_due,
            Decimal("50.00"),
        )
        self.assertEqual(
            self.order.payment_status,
            "Partially Paid",
        )

    def test_payment_after_refund_can_collect_remaining_balance(self):
        self.create_payment("262.50")

        self.create_payment(
            "50.00",
            transaction_type="refund",
        )

        self.create_payment("50.00")

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.net_paid,
            Decimal("262.50"),
        )
        self.assertEqual(
            self.order.balance_due,
            Decimal("0.00"),
        )

    def test_zero_amount_rejected(self):
        with self.assertRaises(ValidationError):
            self.create_payment("0.00")


class PaymentStatusTests(PaymentTestBase):

    def test_pending_payment_excluded_from_total(self):
        self.create_payment(
            "100.00",
            status="pending",
        )

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.total_paid,
            Decimal("0.00"),
        )
        self.assertEqual(
            self.order.balance_due,
            Decimal("262.50"),
        )
        self.assertEqual(
            self.order.payment_status,
            "Unpaid",
        )

    def test_failed_payment_excluded_from_total(self):
        self.create_payment(
            "100.00",
            status="failed",
        )

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.total_paid,
            Decimal("0.00"),
        )
        self.assertEqual(
            self.order.balance_due,
            Decimal("262.50"),
        )
        self.assertEqual(
            self.order.payment_status,
            "Unpaid",
        )
