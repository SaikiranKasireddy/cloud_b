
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


class PaymentMethodCollectionReportTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.staff = User.objects.create_user(
            username="payment_report_staff",
            password="testpass123",
            is_staff=True,
        )

        self.customer_user = User.objects.create_user(
            username="payment_report_customer",
            password="testpass123",
            is_staff=False,
        )

        self.service = Service.objects.create(
            name="Payment Report Service",
            description="Testing payment method report",
            starting_price=Decimal("1000.00"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Report Customer",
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
        method="upi",
        transaction_type="payment",
        status="completed",
        days_offset=0,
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
        )

        payment.full_clean()
        payment.save()

        return payment

    def get_report(self, query_params=None):
        self.client.force_login(self.staff)

        return self.client.get(
            reverse("payment_method_collection_report"),
            query_params or {},
        )

    def test_collections_are_grouped_by_payment_method(self):
        self.create_transaction("100.00", "upi")
        self.create_transaction("200.00", "cash")
        self.create_transaction("150.00", "card")
        self.create_transaction("50.00", "bank_transfer")
        self.create_transaction("25.00", "other")

        response = self.get_report()

        self.assertEqual(response.status_code, 200)

        report = {
            item["method"]: item
            for item in response.context["payment_method_report"]
        }

        self.assertEqual(report["upi"]["total"], Decimal("100.00"))
        self.assertEqual(report["cash"]["total"], Decimal("200.00"))
        self.assertEqual(report["card"]["total"], Decimal("150.00"))
        self.assertEqual(
            report["bank_transfer"]["total"],
            Decimal("50.00"),
        )
        self.assertEqual(report["other"]["total"], Decimal("25.00"))

    def test_payment_method_transaction_counts(self):
        self.create_transaction("100.00", "upi")
        self.create_transaction("50.00", "upi")
        self.create_transaction("75.00", "cash")

        response = self.get_report()

        report = {
            item["method"]: item
            for item in response.context["payment_method_report"]
        }

        self.assertEqual(report["upi"]["transaction_count"], 2)
        self.assertEqual(report["cash"]["transaction_count"], 1)

    def test_refunds_are_reported_separately(self):
        self.create_transaction("200.00", "upi")
        self.create_transaction(
            "50.00",
            "upi",
            transaction_type="refund",
        )

        response = self.get_report()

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

        report = {
            item["method"]: item
            for item in response.context["payment_method_report"]
        }

        self.assertEqual(report["upi"]["total"], Decimal("200.00"))

    def test_pending_and_failed_transactions_are_excluded(self):
        self.create_transaction("100.00", "upi")
        self.create_transaction("200.00", "cash", status="pending")
        self.create_transaction("300.00", "card", status="failed")

        response = self.get_report()

        self.assertEqual(
            response.context["total_collections"],
            Decimal("100.00"),
        )

        self.assertEqual(
            response.context["completed_payment_count"],
            1,
        )

    def test_transactions_outside_date_range_are_excluded(self):
        self.create_transaction("100.00", "upi", days_offset=-5)
        self.create_transaction("200.00", "cash", days_offset=0)

        start_date = self.report_date.isoformat()
        end_date = self.report_date.isoformat()

        response = self.get_report({
            "start_date": start_date,
            "end_date": end_date,
        })

        self.assertEqual(
            response.context["total_collections"],
            Decimal("200.00"),
        )

    def test_all_payment_methods_are_displayed_even_without_transactions(self):
        response = self.get_report()

        report = response.context["payment_method_report"]

        self.assertEqual(len(report), 5)

        for item in report:
            self.assertEqual(item["total"], Decimal("0.00"))
            self.assertEqual(item["transaction_count"], 0)

    def test_non_staff_cannot_access_report(self):
        self.client.force_login(self.customer_user)

        response = self.client.get(
            reverse("payment_method_collection_report")
        )

        self.assertEqual(response.status_code, 403)

    def test_staff_can_access_report(self):
        response = self.get_report()

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "boutique/payment_method_collection_report.html",
        )
