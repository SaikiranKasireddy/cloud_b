
from datetime import date, datetime, time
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


class MonthlyCollectionReportTests(TestCase):

    def setUp(self):

        User = get_user_model()

        self.staff_user = User.objects.create_user(
            username="monthly_report_staff",
            password="testpassword123",
            is_staff=True,
        )

        self.customer_user = User.objects.create_user(
            username="monthly_report_customer",
            password="testpassword123",
            is_staff=False,
        )

        self.service = Service.objects.create(
            name="Monthly Report Test Service",
            description="Monthly collection report testing",
            starting_price=Decimal("1000.00"),
        )

        self.report_url = reverse(
            "monthly_collection_report"
        )

        self.report_month = date(2026, 11, 1)

        self.client.force_login(self.staff_user)

    def create_order(self, agreed_amount="1000.00"):

        customer_request = CustomerRequest.objects.create(
            customer_name="Monthly Test Customer",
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

    def get_monthly_report(self, month="2026-11"):

        return self.client.get(
            self.report_url,
            {"month": month},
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

        response = self.get_monthly_report()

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

    def test_pending_and_failed_transactions_excluded_from_collections(self):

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

        response = self.get_monthly_report()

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

    def test_transactions_outside_selected_month_are_excluded(self):

        order = self.create_order("1000.00")

        november_date = timezone.make_aware(
            datetime(2026, 11, 15, 12, 0, 0),
            timezone.get_current_timezone(),
        )

        october_date = timezone.make_aware(
            datetime(2026, 10, 31, 23, 59, 59),
            timezone.get_current_timezone(),
        )

        december_date = timezone.make_aware(
            datetime(2026, 12, 1, 0, 0, 0),
            timezone.get_current_timezone(),
        )

        self.create_payment(
            order,
            "100.00",
            payment_date=november_date,
        )

        self.create_payment(
            order,
            "200.00",
            payment_date=october_date,
        )

        self.create_payment(
            order,
            "300.00",
            payment_date=december_date,
        )

        response = self.get_monthly_report()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["total_collections"],
            Decimal("100.00"),
        )

        self.assertEqual(
            response.context["transactions"].count(),
            1,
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

        response = self.get_monthly_report()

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

    def test_invalid_month_falls_back_to_current_month(self):

        response = self.get_monthly_report("2026-13")

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            response.context["month_error"]
        )

        self.assertEqual(
            response.context["selected_month"],
            date(
                timezone.localdate().year,
                timezone.localdate().month,
                1,
            ),
        )

    def test_staff_user_can_access_report(self):

        response = self.get_monthly_report()

        self.assertEqual(response.status_code, 200)

        self.assertTemplateUsed(
            response,
            "boutique/monthly_collection_report.html",
        )

    def test_non_staff_user_cannot_access_report(self):

        self.client.force_login(self.customer_user)

        response = self.get_monthly_report()

        self.assertEqual(
            response.status_code,
            403,
        )

    def test_december_to_january_month_boundary(self):

        order = self.create_order("1000.00")

        november_date = timezone.make_aware(
            datetime(2026, 11, 30, 23, 59, 59),
            timezone.get_current_timezone(),
        )

        december_date = timezone.make_aware(
            datetime(2026, 12, 1, 0, 0, 0),
            timezone.get_current_timezone(),
        )

        january_date = timezone.make_aware(
            datetime(2027, 1, 1, 0, 0, 0),
            timezone.get_current_timezone(),
        )

        self.create_payment(
            order,
            "100.00",
            payment_date=november_date,
        )

        self.create_payment(
            order,
            "200.00",
            payment_date=december_date,
        )

        self.create_payment(
            order,
            "300.00",
            payment_date=january_date,
        )

        response = self.get_monthly_report("2026-12")

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["total_collections"],
            Decimal("200.00"),
        )

        self.assertEqual(
            response.context["transactions"].count(),
            1,
        )
