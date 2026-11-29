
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


class FinancialReconciliationReportTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.staff = User.objects.create_user(
            username="reconciliation_staff",
            password="testpass123",
            is_staff=True,
        )

        self.client.force_login(self.staff)

        self.service = Service.objects.create(
            name="Reconciliation Test Service",
            description="Financial reconciliation testing",
            starting_price=Decimal("1000.00"),
        )

        self.order = self.create_order(
            "Reconciliation Customer",
            "1000.00",
        )

        self.url = reverse("financial_reconciliation_report")

    def create_order(self, customer_name, amount, status="confirmed"):
        customer_request = CustomerRequest.objects.create(
            customer_name=customer_name,
            phone="9876543210",
            service=self.service,
        )

        quotation = Quotation.objects.create(
            customer_request=customer_request,
            status="accepted",
        )

        return Order.objects.create(
            customer_request=customer_request,
            quotation=quotation,
            agreed_amount=Decimal(str(amount)),
            status=status,
        )

    def create_payment(
        self,
        order,
        amount,
        transaction_type="payment",
        status="completed",
    ):
        payment = Payment(
            order=order,
            amount=Decimal(str(amount)),
            transaction_type=transaction_type,
            payment_method="upi",
            status=status,
            transaction_reference="RECON-TEST-001",
        )
        payment.full_clean()
        payment.save()
        return payment

    def test_staff_can_access_report(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

    def test_completed_payment_and_refund_totals(self):
        self.create_payment(self.order, "200.00")
        self.create_payment(
            self.order,
            "50.00",
            transaction_type="refund",
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["total_collections"],
            Decimal("200.00"),
        )
        self.assertEqual(
            response.context["total_refunds"],
            Decimal("50.00"),
        )
        self.assertEqual(
            response.context["net_collections"],
            Decimal("150.00"),
        )

    def test_outstanding_balance_is_calculated_correctly(self):
        self.create_payment(self.order, "300.00")

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["total_order_value"],
            Decimal("1000.00"),
        )
        self.assertEqual(
            response.context["total_outstanding"],
            Decimal("700.00"),
        )

    def test_refund_increases_outstanding_balance(self):
        self.create_payment(self.order, "300.00")
        self.create_payment(
            self.order,
            "50.00",
            transaction_type="refund",
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["total_outstanding"],
            Decimal("750.00"),
        )

    def test_reconciliation_difference_is_zero(self):
        self.create_payment(self.order, "300.00")
        self.create_payment(
            self.order,
            "50.00",
            transaction_type="refund",
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["reconciliation_difference"],
            Decimal("0.00"),
        )

    def test_pending_and_failed_transactions_are_not_collections(self):
        self.create_payment(self.order, "100.00")
        self.create_payment(
            self.order,
            "50.00",
            status="pending",
        )
        self.create_payment(
            self.order,
            "25.00",
            status="failed",
        )

        response = self.client.get(self.url)
        context = response.context

        self.assertEqual(
            context["total_collections"],
            Decimal("100.00"),
        )
        self.assertEqual(context["pending_count"], 1)
        self.assertEqual(
            context["pending_amount"],
            Decimal("50.00"),
        )
        self.assertEqual(context["failed_count"], 1)
        self.assertEqual(
            context["failed_amount"],
            Decimal("25.00"),
        )

    def test_cancelled_orders_are_excluded(self):
        cancelled_order = self.create_order(
            "Cancelled Customer",
            "500.00",
            status="cancelled",
        )

        self.create_payment(cancelled_order, "100.00")

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["order_count"],
            1,
        )
        self.assertEqual(
            response.context["total_order_value"],
            Decimal("1000.00"),
        )
        self.assertEqual(
            response.context["total_collections"],
            Decimal("0.00"),
        )

    def test_non_staff_user_is_forbidden(self):
        self.client.logout()

        user = get_user_model().objects.create_user(
            username="reconciliation_customer",
            password="testpass123",
            is_staff=False,
        )

        self.client.force_login(user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)
