
from datetime import datetime, time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from boutique.models import (
    Service,
    CustomerRequest,
    Quotation,
    Order,
    Payment,
)


class DailyCollectionReportTests(TestCase):

    def setUp(self):
        self.report_date = timezone.datetime(
            2026, 11, 28
        ).date()

        self.service = Service.objects.create(
            name="Report Test Service",
            description="Daily collection report testing",
            starting_price=Decimal("1000.00"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Report Test Customer",
            phone="9999999999",
            email="reporttest@example.com",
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
            username="report_staff",
            password="testpassword123",
            is_staff=True,
        )

        self.normal_user = User.objects.create_user(
            username="report_customer",
            password="testpassword123",
            is_staff=False,
        )

        self.report_url = "/owner/reports/daily-collections/"

    def create_transaction(
        self,
        amount,
        transaction_type="payment",
        status="completed",
        transaction_day=None,
        payment_method="upi",
    ):
        if transaction_day is None:
            transaction_day = self.report_date

        transaction_datetime = timezone.make_aware(
            datetime.combine(
                transaction_day,
                time(12, 0),
            ),
            timezone.get_current_timezone(),
        )

        payment = Payment(
            order=self.order,
            transaction_type=transaction_type,
            amount=Decimal(str(amount)),
            payment_method=payment_method,
            status=status,
            payment_date=transaction_datetime,
        )
        payment.full_clean()
        payment.save()
        return payment

    def get_report(self, selected_date=None):
        self.client.force_login(self.staff_user)

        if selected_date is None:
            selected_date = self.report_date

        return self.client.get(
            self.report_url,
            {"date": selected_date.isoformat()},
        )

    def test_completed_payment_and_refund_totals(self):
        self.create_transaction("300.00")

        self.create_transaction(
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

    def test_pending_and_failed_transactions_excluded(self):
        self.create_transaction("300.00")

        self.create_transaction(
            "100.00",
            status="pending",
        )

        self.create_transaction(
            "75.00",
            status="failed",
        )

        response = self.get_report()

        self.assertEqual(
            response.context["total_collections"],
            Decimal("300.00"),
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

    def test_transactions_from_other_dates_are_excluded(self):
        self.create_transaction("300.00")

        self.create_transaction(
            "100.00",
            transaction_day=timezone.datetime(
                2026, 11, 27
            ).date(),
        )

        response = self.get_report()

        self.assertEqual(
            response.context["total_collections"],
            Decimal("300.00"),
        )

        self.assertEqual(
            len(response.context["transactions"]),
            1,
        )

    def test_non_staff_user_is_forbidden(self):
        self.client.force_login(self.normal_user)

        response = self.client.get(
            self.report_url,
            {"date": self.report_date.isoformat()},
        )

        self.assertEqual(response.status_code, 403)

    def test_staff_user_can_access_report(self):
        response = self.get_report()

        self.assertEqual(response.status_code, 200)

    def test_invalid_date_falls_back_to_today(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(
            self.report_url,
            {"date": "invalid-date"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["date_error"])
        self.assertEqual(
            response.context["selected_date"],
            timezone.localdate(),
        )

    def test_collections_grouped_by_payment_method(self):
        self.create_transaction(
            "300.00",
            payment_method="upi",
        )

        self.create_transaction(
            "50.00",
            payment_method="upi",
        )

        self.create_transaction(
            "200.00",
            payment_method="cash",
        )

        response = self.get_report()

        self.assertEqual(response.status_code, 200)

        report = {
            item["method"]: item
            for item in response.context["payment_method_report"]
        }

        self.assertEqual(
            report["UPI"]["total"],
            Decimal("350.00"),
        )

        self.assertEqual(
            report["UPI"]["transaction_count"],
            2,
        )

        self.assertEqual(
            report["Cash"]["total"],
            Decimal("200.00"),
        )

        self.assertEqual(
            report["Cash"]["transaction_count"],
            1,
        )