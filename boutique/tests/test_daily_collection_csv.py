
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


class DailyCollectionCSVTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.staff = User.objects.create_user(
            username="daily_csv_staff",
            password="testpass123",
            is_staff=True,
        )

        self.customer_user = User.objects.create_user(
            username="daily_csv_customer",
            password="testpass123",
            is_staff=False,
        )

        self.service = Service.objects.create(
            name="Daily CSV Test Service",
            description="Testing daily CSV export",
            starting_price=Decimal("1000.00"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="CSV Test Customer",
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

    def get_csv(self, date=None):
        self.client.force_login(self.staff)

        params = {}

        if date:
            params["date"] = date

        return self.client.get(
            reverse("daily_collection_report_csv"),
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

    def test_csv_contains_payment_and_refund_transactions(self):
        self.create_transaction("200.00", method="upi")

        self.create_transaction(
            "50.00",
            transaction_type="refund",
            method="upi",
        )

        response = self.get_csv()
        rows = self.read_csv(response)

        self.assertEqual(len(rows), 3)

        self.assertEqual(rows[1][3], "Payment")
        self.assertEqual(rows[1][6], "200.00")

        self.assertEqual(rows[2][3], "Refund")
        self.assertEqual(rows[2][6], "50.00")

    def test_csv_includes_pending_and_failed_transactions(self):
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

    def test_csv_excludes_transactions_outside_selected_date(self):
        self.create_transaction("100.00", days_offset=-1)
        self.create_transaction("200.00", days_offset=0)

        response = self.get_csv(self.report_date.isoformat())
        rows = self.read_csv(response)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][6], "200.00")

    def test_csv_uses_selected_date_in_filename(self):
        response = self.get_csv(self.report_date.isoformat())

        self.assertIn(
            str(self.report_date),
            response["Content-Disposition"],
        )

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
            reverse("daily_collection_report_csv")
        )

        self.assertEqual(response.status_code, 403)
