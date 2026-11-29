
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from boutique.models import (
    Service,
    CustomerRequest,
    Quotation,
    Order,
    Payment,
)


class OrderPaymentLedgerTests(TestCase):

    def setUp(self):

        self.service = Service.objects.create(
            name="Ledger Test Service",
            description="Payment ledger testing",
            starting_price=Decimal("1000.00"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Ledger Test Customer",
            phone="9999999999",
            email="ledger@example.com",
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
            agreed_amount=Decimal("1000.00"),
        )

        User = get_user_model()

        self.staff_user = User.objects.create_user(
            username="ledger_staff",
            password="testpassword123",
            is_staff=True,
        )

        self.normal_user = User.objects.create_user(
            username="ledger_customer",
            password="testpassword123",
            is_staff=False,
        )

        self.ledger_url = reverse(
            "order_payment_ledger",
            args=[self.order.id],
        )

    def create_transaction(
        self,
        amount,
        transaction_type="payment",
        status="completed",
        payment_method="upi",
    ):

        payment = Payment(
            order=self.order,
            transaction_type=transaction_type,
            amount=Decimal(str(amount)),
            payment_method=payment_method,
            status=status,
        )

        payment.full_clean()
        payment.save()

        return payment

    def get_ledger(self):

        self.client.force_login(self.staff_user)

        return self.client.get(self.ledger_url)

    def test_staff_can_access_order_ledger(self):

        response = self.get_ledger()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["order"],
            self.order,
        )

    def test_unpaid_order_shows_full_outstanding_balance(self):

        response = self.get_ledger()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["total_paid"],
            Decimal("0.00"),
        )

        self.assertEqual(
            response.context["total_refunded"],
            Decimal("0.00"),
        )

        self.assertEqual(
            response.context["net_paid"],
            Decimal("0.00"),
        )

        self.assertEqual(
            response.context["outstanding_balance"],
            Decimal("1000.00"),
        )

        self.assertEqual(
            response.context["payment_status"],
            "Unpaid",
        )

    def test_completed_payment_updates_running_balance(self):

        self.create_transaction("400.00")

        response = self.get_ledger()

        self.assertEqual(
            response.context["total_paid"],
            Decimal("400.00"),
        )

        self.assertEqual(
            response.context["net_paid"],
            Decimal("400.00"),
        )

        self.assertEqual(
            response.context["outstanding_balance"],
            Decimal("600.00"),
        )

        self.assertEqual(
            response.context["payment_status"],
            "Partially Paid",
        )

        history = response.context["transaction_history"]

        self.assertEqual(len(history), 1)

        self.assertEqual(
            history[0]["running_balance"],
            Decimal("600.00"),
        )

    def test_refund_increases_running_and_outstanding_balance(self):

        self.create_transaction(
            "500.00",
            transaction_type="payment",
        )

        self.create_transaction(
            "100.00",
            transaction_type="refund",
        )

        response = self.get_ledger()

        self.assertEqual(
            response.context["total_paid"],
            Decimal("500.00"),
        )

        self.assertEqual(
            response.context["total_refunded"],
            Decimal("100.00"),
        )

        self.assertEqual(
            response.context["net_paid"],
            Decimal("400.00"),
        )

        self.assertEqual(
            response.context["outstanding_balance"],
            Decimal("600.00"),
        )

        history = response.context["transaction_history"]

        self.assertEqual(len(history), 2)

        self.assertEqual(
            history[0]["running_balance"],
            Decimal("500.00"),
        )

        self.assertEqual(
            history[1]["running_balance"],
            Decimal("600.00"),
        )

    def test_pending_and_failed_transactions_do_not_change_balance(self):

        self.create_transaction(
            "200.00",
            status="pending",
        )

        self.create_transaction(
            "100.00",
            status="failed",
        )

        response = self.get_ledger()

        self.assertEqual(
            response.context["total_paid"],
            Decimal("0.00"),
        )

        self.assertEqual(
            response.context["outstanding_balance"],
            Decimal("1000.00"),
        )

        history = response.context["transaction_history"]

        self.assertEqual(len(history), 2)

        for item in history:
            self.assertEqual(
                item["running_balance"],
                Decimal("1000.00"),
            )

    def test_fully_paid_order_shows_paid_status(self):

        self.create_transaction("1000.00")

        response = self.get_ledger()

        self.assertEqual(
            response.context["net_paid"],
            Decimal("1000.00"),
        )

        self.assertEqual(
            response.context["outstanding_balance"],
            Decimal("0.00"),
        )

        self.assertEqual(
            response.context["payment_status"],
            "Paid",
        )

    def test_non_staff_user_cannot_access_ledger(self):

        self.client.force_login(self.normal_user)

        response = self.client.get(self.ledger_url)

        self.assertEqual(response.status_code, 403)

    def test_nonexistent_order_returns_404(self):

        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse(
                "order_payment_ledger",
                args=[999999],
            )
        )

        self.assertEqual(response.status_code, 404)
