
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from boutique.models import (
    Service,
    CustomerRequest,
    Quotation,
    Order,
    Payment,
)


class OutstandingBalanceReportTests(TestCase):

    def setUp(self):

        self.service = Service.objects.create(
            name="Outstanding Test Service",
            description="Outstanding balance testing",
            starting_price=Decimal("1000.00"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Outstanding Test Customer",
            phone="9999999999",
            email="outstanding@example.com",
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
            username="outstanding_staff",
            password="testpassword123",
            is_staff=True,
        )

        self.normal_user = User.objects.create_user(
            username="outstanding_customer",
            password="testpassword123",
            is_staff=False,
        )

        self.report_url = (
            "/owner/reports/outstanding-balances/"
        )

    def create_order(
        self,
        customer_name,
        agreed_amount="1000.00",
        status="confirmed",
    ):

        customer_request = CustomerRequest.objects.create(
            customer_name=customer_name,
            phone="9888888888",
            email="{}@example.com".format(
                customer_name.lower().replace(" ", "")
            ),
            service=self.service,
            status="confirmed",
        )

        quotation = Quotation.objects.create(
            customer_request=customer_request,
            status="accepted",
        )

        return Order.objects.create(
            customer_request=customer_request,
            quotation=quotation,
            agreed_amount=Decimal(str(agreed_amount)),
            status=status,
        )

    def create_transaction(
        self,
        order,
        amount,
        transaction_type="payment",
        status="completed",
        payment_method="upi",
    ):

        payment = Payment(
            order=order,
            transaction_type=transaction_type,
            amount=Decimal(str(amount)),
            payment_method=payment_method,
            status=status,
        )

        payment.full_clean()
        payment.save()

        return payment

    def get_report(self):

        self.client.force_login(self.staff_user)

        return self.client.get(self.report_url)

    def test_unpaid_order_shows_full_outstanding_balance(self):

        response = self.get_report()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["outstanding_order_count"],
            1,
        )

        self.assertEqual(
            response.context["total_outstanding"],
            Decimal("1000.00"),
        )

        order = response.context["outstanding_orders"][0]

        self.assertEqual(
            order.report_balance_due,
            Decimal("1000.00"),
        )

        self.assertEqual(
            order.report_payment_status,
            "Unpaid",
        )

    def test_partially_paid_order_shows_remaining_balance(self):

        self.create_transaction(
            self.order,
            "400.00",
        )

        response = self.get_report()

        order = response.context["outstanding_orders"][0]

        self.assertEqual(
            order.report_total_paid,
            Decimal("400.00"),
        )

        self.assertEqual(
            order.report_balance_due,
            Decimal("600.00"),
        )

        self.assertEqual(
            order.report_payment_status,
            "Partially Paid",
        )

    def test_fully_paid_order_is_excluded(self):

        self.create_transaction(
            self.order,
            "1000.00",
        )

        response = self.get_report()

        self.assertEqual(
            response.context["outstanding_order_count"],
            0,
        )

        self.assertEqual(
            response.context["total_outstanding"],
            Decimal("0.00"),
        )

    def test_refund_increases_outstanding_balance(self):

        self.create_transaction(
            self.order,
            "500.00",
        )

        self.create_transaction(
            self.order,
            "100.00",
            transaction_type="refund",
        )

        response = self.get_report()

        order = response.context["outstanding_orders"][0]

        self.assertEqual(
            order.report_total_paid,
            Decimal("500.00"),
        )

        self.assertEqual(
            order.report_total_refunded,
            Decimal("100.00"),
        )

        self.assertEqual(
            order.report_net_paid,
            Decimal("400.00"),
        )

        self.assertEqual(
            order.report_balance_due,
            Decimal("600.00"),
        )

    def test_pending_and_failed_transactions_are_ignored(self):

        self.create_transaction(
            self.order,
            "200.00",
            status="pending",
        )

        self.create_transaction(
            self.order,
            "100.00",
            status="failed",
        )

        response = self.get_report()

        order = response.context["outstanding_orders"][0]

        self.assertEqual(
            order.report_total_paid,
            Decimal("0.00"),
        )

        self.assertEqual(
            order.report_balance_due,
            Decimal("1000.00"),
        )

    def test_cancelled_order_is_excluded(self):

        self.order.status = "cancelled"
        self.order.save()

        response = self.get_report()

        self.assertEqual(
            response.context["outstanding_order_count"],
            0,
        )

    def test_non_staff_user_is_forbidden(self):

        self.client.force_login(self.normal_user)

        response = self.client.get(self.report_url)

        self.assertEqual(response.status_code, 403)

    def test_staff_user_can_access_report(self):

        response = self.get_report()

        self.assertEqual(response.status_code, 200)
