
import csv
import io
from datetime import datetime, time, timedelta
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


class DateRangeCollectionCSVTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.staff = User.objects.create_user(
            username="date_range_csv_staff",
            password="testpass123",
            is_staff=True,
        )

        self.customer_user = User.objects.create_user(
            username="date_range_csv_customer",
            password="testpass123",
            is_staff=False,
        )

        self.service = Service.objects.create(
            name="Date Range CSV Test Service",
            description="Testing date range CSV export",
            starting_price=Decimal("1000.00"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Date Range CSV Customer",
            phone="9876543210",
            service=self.service,
            status="progress",
        )

        self.quotation = Quotation.objects.create(
            customer_request=self.customer_request,
            status="accepted",
        )

        self.order = Order.objects.create(
            customer_request=self.customer_request,
            quotation=self.quotation,
            agreed_amount=Decimal("1000.00"),
            status="confirmed",
        )

        self.report_date = timezone.localdate()

    def create_transaction(
        self,
        amount,
        transaction_type="payment",
        status="completed",
        method="upi",
        days_offset=0,
        notes="",
    ):
        transaction_date = timezone.make_aware(
            datetime.combine(
                self.report_date + timedelta(days=days_offset),
                time(12, 0),
            ),
            timezone.get_current_timezone(),
        )

        payment = Payment(
            order=self.order,
            transaction_type=transaction_type,
            amount=Decimal(str(amount)),
            payment_method=method,
            status=status,
            payment_date=transaction_date,
            notes=notes,
        )

        payment.full_clean()
        payment.save()

        return payment

    def get_csv(self, start_date=None, end_date=None):
        self.client.force_login(self.staff)

        params = {}

        if start_date:
            params["start_date"] = start_date

        if end_date:
            params["end_date"] = end_date

        return self.client.get(
            reverse("date_range_collection_report_csv"),
            params,
        )

    def read_csv(self, response):
        content = response.content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(content)))

    def test_csv_download_response(self):
        self.create_transaction("100.00")

        response = self.get_csv()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "text/csv; charset=utf-8",
        )
        self.assertIn(
            "attachment;",
            response["Content-Disposition"],
        )

    def test_csv_contains_correct_headers(self):
        response = self.get_csv()

        rows = self.read_csv(response)

        self.assertEqual(
            rows[0],
            [
                "Date",
                "Order Number",
                "Customer",
                "Transaction Type",
                "Payment Method",
                "Status",
                "Amount",
                "Reference",
            ],
        )

    def test_csv_contains_payments_and_refunds(self):
        self.create_transaction("200.00")

        self.create_transaction(
            "50.00",
            transaction_type="refund",
        )

        response = self.get_csv()
        rows = self.read_csv(response)

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1][3], "Payment")
        self.assertEqual(rows[2][3], "Refund")

    def test_pending_and_failed_transactions_are_included(self):
        self.create_transaction("100.00", status="completed")
        self.create_transaction("200.00", status="pending")
        self.create_transaction("300.00", status="failed")

        response = self.get_csv()
        rows = self.read_csv(response)

        self.assertEqual(len(rows), 4)

        statuses = [row[5] for row in rows[1:]]

        self.assertIn("Completed", statuses)
        self.assertIn("Pending", statuses)
        self.assertIn("Failed", statuses)

    def test_transactions_outside_date_range_are_excluded(self):
        self.create_transaction("100.00", days_offset=-5)
        self.create_transaction("200.00", days_offset=0)

        selected_date = self.report_date.isoformat()

        response = self.get_csv(selected_date, selected_date)
        rows = self.read_csv(response)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][6], "200.00")

    def test_start_and_end_dates_are_inclusive(self):
        self.create_transaction("100.00", days_offset=0)
        self.create_transaction("200.00", days_offset=-1)

        start_date = (
            self.report_date - timedelta(days=1)
        ).isoformat()

        end_date = self.report_date.isoformat()

        response = self.get_csv(start_date, end_date)
        rows = self.read_csv(response)

        self.assertEqual(len(rows), 3)

    def test_csv_filename_contains_date_range(self):
        start_date = self.report_date.isoformat()
        end_date = self.report_date.isoformat()

        response = self.get_csv(start_date, end_date)

        self.assertIn(
            start_date,
            response["Content-Disposition"],
        )

        self.assertIn(
            end_date,
            response["Content-Disposition"],
        )

    def test_invalid_dates_fall_back_to_current_month(self):
        self.create_transaction("100.00")

        response = self.get_csv("invalid-date", "invalid-date")
        rows = self.read_csv(response)

        self.assertEqual(len(rows), 2)

    def test_reversed_date_range_falls_back_to_current_month(self):
        self.create_transaction("100.00")

        response = self.get_csv(
            self.report_date.isoformat(),
            (
                self.report_date - timedelta(days=1)
            ).isoformat(),
        )

        rows = self.read_csv(response)

        self.assertEqual(len(rows), 2)

    def test_csv_does_not_expose_internal_notes(self):
        self.create_transaction(
            "100.00",
            notes="PRIVATE INTERNAL NOTE",
        )

        response = self.get_csv()

        self.assertNotIn(
            b"PRIVATE INTERNAL NOTE",
            response.content,
        )

    def test_non_staff_cannot_download_csv(self):
        self.client.force_login(self.customer_user)

        response = self.client.get(
            reverse("date_range_collection_report_csv")
        )

        self.assertEqual(response.status_code, 403)
