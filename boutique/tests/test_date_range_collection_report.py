
from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from boutique.models import (
    Service,
    CustomerRequest,
    Quotation,
    Order,
    Payment,
)


class DateRangeCollectionReportTests(TestCase):

    def setUp(self):

        User = get_user_model()

        self.staff_user = User.objects.create_user(
            username="date_range_staff",
            password="testpassword123",
            is_staff=True,
        )

        self.customer_user = User.objects.create_user(
            username="date_range_customer",
            password="testpassword123",
            is_staff=False,
        )

        self.service = Service.objects.create(
            name="Date Range Test Service",
            description="Date range collection report testing",
            starting_price=Decimal("1000.00"),
        )

        self.report_url = reverse(
            "date_range_collection_report"
        )

        self.client.force_login(self.staff_user)

    def create_order(self, agreed_amount="1000.00"):

        customer_request = CustomerRequest.objects.create(
            customer_name="Date Range Test Customer",
            phone="9876543210",
            service=self.service,
            status="confirmed",
        )

        quotation = Quotation.objects.create(
            customer_request=customer_request,
            status="accepted",
        )

        order = Order.objects.create(
            customer_request=customer_request,
            quotation=quotation,
            agreed_amount=Decimal(agreed_amount),
            status="confirmed",
        )

        return order

    def create_payment(
        self,
        order,
        amount,
        transaction_type="payment",
        status="completed",
        payment_method="upi",
        payment_date=None,
    ):

        if payment_date is None:
            payment_date = timezone.make_aware(
                datetime(2026, 11, 15, 12, 0, 0),
                timezone.get_current_timezone(),
            )

        payment = Payment(
            order=order,
            transaction_type=transaction_type,
            amount=Decimal(amount),
            payment_method=payment_method,
            status=status,
            payment_date=payment_date,
        )

        payment.full_clean()
        payment.save()

        return payment

    def get_report(
        self,
        start_date="2026-11-01",
        end_date="2026-11-30",
    ):

        return self.client.get(
            self.report_url,
            {
                "start_date": start_date,
                "end_date": end_date,
            },
        )

    def test_completed_payment_and_refund_totals(self):

        order = self.create_order("1000.00")

        self.create_payment(
            order,
            "300.00",
            transaction_type="payment",
        )

        self.create_payment(
            order,
            "50.00",
            transaction_type="refund",
        )

        response = self.get_report()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["total_collections"],
            Decimal("300.00"),
        )

        self.assertEqual(
            response.context["total_refunds"],
            Decimal("50.00"),
        )

        self.assertEqual(
            response.context["net_collections"],
            Decimal("250.00"),
        )

        self.assertEqual(
            response.context["completed_payment_count"],
            1,
        )

        self.assertEqual(
            response.context["completed_refund_count"],
            1,
        )

    def test_pending_and_failed_excluded_from_collection_totals(self):

        order = self.create_order("1000.00")

        self.create_payment(
            order,
            "200.00",
            status="completed",
        )

        self.create_payment(
            order,
            "100.00",
            status="pending",
        )

        self.create_payment(
            order,
            "75.00",
            status="failed",
        )

        response = self.get_report()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["total_collections"],
            Decimal("200.00"),
        )

        self.assertEqual(
            response.context["pending_count"],
            1,
        )

        self.assertEqual(
            response.context["pending_amount"],
            Decimal("100.00"),
        )

        self.assertEqual(
            response.context["failed_count"],
            1,
        )

        self.assertEqual(
            response.context["failed_amount"],
            Decimal("75.00"),
        )

    def test_transactions_outside_selected_range_are_excluded(self):

        order = self.create_order("1000.00")

        dates = [
            ("2026-10-31 23:59:59", "100.00"),
            ("2026-11-10 12:00:00", "200.00"),
            ("2026-11-20 12:00:00", "300.00"),
            ("2026-12-01 00:00:00", "100.00"),
        ]

        for date_string, amount in dates:

            transaction_date = timezone.make_aware(
                datetime.strptime(
                    date_string,
                    "%Y-%m-%d %H:%M:%S",
                ),
                timezone.get_current_timezone(),
            )

            self.create_payment(
                order,
                amount,
                payment_date=transaction_date,
            )

        response = self.get_report(
            "2026-11-01",
            "2026-11-30",
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["total_collections"],
            Decimal("500.00"),
        )

        self.assertEqual(
            response.context["transactions"].count(),
            2,
        )

    def test_start_and_end_dates_are_inclusive(self):

        order = self.create_order("1000.00")

        start_datetime = timezone.make_aware(
            datetime(2026, 11, 1, 0, 0, 0),
            timezone.get_current_timezone(),
        )

        end_datetime = timezone.make_aware(
            datetime(2026, 11, 30, 23, 59, 59),
            timezone.get_current_timezone(),
        )

        self.create_payment(
            order,
            "100.00",
            payment_date=start_datetime,
        )

        self.create_payment(
            order,
            "200.00",
            payment_date=end_datetime,
        )

        response = self.get_report(
            "2026-11-01",
            "2026-11-30",
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["total_collections"],
            Decimal("300.00"),
        )

        self.assertEqual(
            response.context["transactions"].count(),
            2,
        )

    def test_payment_method_wise_grouping(self):

        order = self.create_order("1000.00")

        self.create_payment(
            order,
            "200.00",
            payment_method="upi",
        )

        self.create_payment(
            order,
            "300.00",
            payment_method="cash",
        )

        self.create_payment(
            order,
            "100.00",
            payment_method="upi",
        )

        response = self.get_report()

        self.assertEqual(response.status_code, 200)

        method_report = {
            item["method"]: item
            for item in response.context["payment_method_report"]
        }

        self.assertEqual(
            method_report["UPI"]["total"],
            Decimal("300.00"),
        )

        self.assertEqual(
            method_report["UPI"]["transaction_count"],
            2,
        )

        self.assertEqual(
            method_report["Cash"]["total"],
            Decimal("300.00"),
        )

        self.assertEqual(
            method_report["Cash"]["transaction_count"],
            1,
        )

    def test_invalid_date_falls_back_to_current_month(self):

        response = self.get_report(
            "invalid-date",
            "2026-11-30",
        )

        today = timezone.localdate()

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            response.context["date_error"]
        )

        self.assertEqual(
            response.context["start_date"],
            today.replace(day=1),
        )

        self.assertEqual(
            response.context["end_date"],
            today,
        )

    def test_reversed_date_range_falls_back_to_current_month(self):

        response = self.get_report(
            "2026-11-30",
            "2026-11-01",
        )

        today = timezone.localdate()

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            response.context["date_range_error"]
        )

        self.assertEqual(
            response.context["start_date"],
            today.replace(day=1),
        )

        self.assertEqual(
            response.context["end_date"],
            today,
        )

    def test_staff_access_and_non_staff_rejection(self):

        staff_response = self.get_report()

        self.assertEqual(
            staff_response.status_code,
            200,
        )

        self.client.force_login(self.customer_user)

        customer_response = self.get_report()

        self.assertEqual(
            customer_response.status_code,
            403,
        )
