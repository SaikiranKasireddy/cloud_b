
import csv
from decimal import Decimal
from io import StringIO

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


class PaymentMethodCollectionCSVTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.staff = User.objects.create_user(
            username="csv_staff",
            password="testpass123",
            is_staff=True,
        )

        self.client.force_login(self.staff)

        service = Service.objects.create(
            name="CSV Test Service",
            description="CSV testing",
            starting_price=Decimal("1000.00"),
        )

        customer_request = CustomerRequest.objects.create(
            customer_name="CSV Test Customer",
            phone="9876543210",
            service=service,
        )

        quotation = Quotation.objects.create(
            customer_request=customer_request,
            status="accepted",
        )

        self.order = Order.objects.create(
            customer_request=customer_request,
            quotation=quotation,
            agreed_amount=Decimal("1000.00"),
            status="confirmed",
        )

        self.url = reverse(
            "payment_method_collection_report_csv"
        )

    def create_payment(
        self,
        amount,
        payment_method="upi",
        transaction_type="payment",
        status="completed",
        payment_date=None,
    ):
        payment = Payment(
            order=self.order,
            amount=Decimal(str(amount)),
            payment_method=payment_method,
            transaction_type=transaction_type,
            status=status,
            payment_date=payment_date or timezone.now(),
            transaction_reference="CSV-REF-001",
        )
        payment.full_clean()
        payment.save()
        return payment

    def get_csv_rows(self, response):
        content = response.content.decode("utf-8-sig")
        return list(csv.reader(StringIO(content)))

    def test_download_response_and_filename(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "text/csv; charset=utf-8",
        )
        self.assertIn(
            "payment-method-report-",
            response["Content-Disposition"],
        )

    def test_all_five_payment_methods_are_in_summary(self):
        response = self.client.get(self.url)
        rows = self.get_csv_rows(response)

        summary_rows = rows[2:7]
        methods = [row[0] for row in summary_rows]

        self.assertEqual(
            methods,
            [
                "Cash",
                "UPI",
                "Bank Transfer",
                "Card",
                "Other",
            ],
        )

    def test_completed_collections_grouped_by_method(self):
        self.create_payment("200.00", payment_method="upi")
        self.create_payment("150.00", payment_method="cash")
        self.create_payment("100.00", payment_method="card")

        response = self.client.get(self.url)
        rows = self.get_csv_rows(response)

        summary = {
            row[0]: row
            for row in rows[2:7]
        }

        self.assertEqual(summary["UPI"][1], "200")
        self.assertEqual(summary["Cash"][1], "150")
        self.assertEqual(summary["Card"][1], "100")

    def test_zero_value_methods_are_included(self):
        response = self.client.get(self.url)
        rows = self.get_csv_rows(response)

        summary = {
            row[0]: row
            for row in rows[2:7]
        }

        self.assertEqual(summary["Cash"][1], "0.00")
        self.assertEqual(summary["Cash"][2], "0")

    def test_refunds_are_reported_separately(self):
        self.create_payment(
            "300.00",
            payment_method="upi",
        )
        self.create_payment(
            "50.00",
            payment_method="upi",
            transaction_type="refund",
        )

        response = self.client.get(self.url)
        rows = self.get_csv_rows(response)

        refund_row = next(
            row for row in rows
            if row and row[0] == "Completed Refunds"
        )

        net_row = next(
            row for row in rows
            if row and row[0] == "NET COLLECTIONS"
        )

        self.assertEqual(refund_row[1], "50")
        self.assertEqual(net_row[1], "250.00")

    def test_pending_and_failed_transactions_are_in_details(self):
        self.create_payment(
            "100.00",
            status="completed",
        )
        self.create_payment(
            "50.00",
            status="pending",
        )
        self.create_payment(
            "25.00",
            status="failed",
        )

        response = self.client.get(self.url)
        rows = self.get_csv_rows(response)

        detail_start = rows.index(["TRANSACTION DETAILS"])
        detail_rows = rows[detail_start + 2:]

        statuses = [row[5] for row in detail_rows]

        self.assertIn("Completed", statuses)
        self.assertIn("Pending", statuses)
        self.assertIn("Failed", statuses)

    def test_transactions_outside_selected_range_are_excluded(self):
        self.create_payment(
            "100.00",
            payment_date=timezone.make_aware(
                timezone.datetime(2026, 11, 15, 12, 0)
            ),
        )

        self.create_payment(
            "100.00",
            payment_date=timezone.make_aware(
                timezone.datetime(2026, 12, 15, 12, 0)
            ),
        )

        response = self.client.get(
            self.url,
            {
                "start_date": "2026-11-01",
                "end_date": "2026-11-30",
            },
        )

        rows = self.get_csv_rows(response)
        detail_start = rows.index(["TRANSACTION DETAILS"])
        detail_rows = rows[detail_start + 2:]

        self.assertEqual(len(detail_rows), 1)
        self.assertEqual(detail_rows[0][6], "100.00")

    def test_internal_notes_are_not_exported(self):
        payment = self.create_payment("100.00")
        payment.notes = "Confidential internal note"
        payment.save(update_fields=["notes"])

        response = self.client.get(self.url)
        content = response.content.decode("utf-8-sig")

        self.assertNotIn(
            "Confidential internal note",
            content,
        )

    def test_non_staff_user_is_forbidden(self):
        self.client.logout()

        user = get_user_model().objects.create_user(
            username="csv_customer",
            password="testpass123",
            is_staff=False,
        )

        self.client.force_login(user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)
