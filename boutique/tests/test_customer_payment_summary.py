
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


class CustomerPaymentSummaryTests(TestCase):

    def setUp(self):

        self.service = Service.objects.create(
            name="Customer Payment Test Service",
            description="Customer payment summary testing",
            starting_price=Decimal("262.50"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Payment Test Customer",
            phone="9999999999",
            email="payment@example.com",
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
            agreed_amount=Decimal("262.50"),
        )

        self.payment_url = reverse(
            "customer_payment_summary",
            args=[self.quotation.customer_access_token],
        )

    def create_transaction(
        self,
        amount,
        transaction_type="payment",
        status="completed",
        payment_method="upi",
        notes="",
    ):

        payment = Payment(
            order=self.order,
            transaction_type=transaction_type,
            amount=Decimal(str(amount)),
            payment_method=payment_method,
            status=status,
            notes=notes,
        )

        payment.full_clean()
        payment.save()

        return payment

    def get_payment_summary(self):

        return self.client.get(self.payment_url)

    def test_customer_can_view_payment_summary_with_valid_token(self):

        response = self.get_payment_summary()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["quotation"],
            self.quotation,
        )

        self.assertEqual(
            response.context["order"],
            self.order,
        )

    def test_payment_and_refund_totals_are_calculated_correctly(self):

        self.create_transaction(
            "200.00",
            transaction_type="payment",
        )

        self.create_transaction(
            "50.00",
            transaction_type="refund",
        )

        response = self.get_payment_summary()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["total_paid"],
            Decimal("200.00"),
        )

        self.assertEqual(
            response.context["total_refunded"],
            Decimal("50.00"),
        )

        self.assertEqual(
            response.context["net_paid"],
            Decimal("150.00"),
        )

        self.assertEqual(
            response.context["outstanding_balance"],
            Decimal("112.50"),
        )

        self.assertEqual(
            response.context["payment_status"],
            "Partially Paid",
        )

    def test_pending_and_failed_transactions_are_excluded(self):

        self.create_transaction(
            "200.00",
            status="pending",
        )

        self.create_transaction(
            "100.00",
            status="failed",
        )

        response = self.get_payment_summary()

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
            Decimal("262.50"),
        )

        self.assertEqual(
            response.context["transactions"].count(),
            0,
        )

    def test_invalid_token_returns_404(self):

        response = self.client.get(
            reverse(
                "customer_payment_summary",
                args=["invalid-customer-token"],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_hidden_quotation_status_returns_404(self):

        self.quotation.status = "draft"
        self.quotation.save(update_fields=["status"])

        response = self.get_payment_summary()

        self.assertEqual(response.status_code, 404)

    def test_quotation_without_order_shows_no_order_state(self):

        self.order.delete()

        response = self.get_payment_summary()

        self.assertEqual(response.status_code, 200)

        self.assertIsNone(response.context["order"])

    def test_internal_notes_are_not_exposed_to_customer(self):

        self.order.notes = "CONFIDENTIAL INTERNAL ORDER NOTE"
        self.order.save(update_fields=["notes"])

        self.create_transaction(
            "100.00",
            notes="CONFIDENTIAL INTERNAL PAYMENT NOTE",
        )

        response = self.get_payment_summary()

        self.assertEqual(response.status_code, 200)

        page_content = response.content.decode("utf-8")

        self.assertNotIn(
            "CONFIDENTIAL INTERNAL ORDER NOTE",
            page_content,
        )

        self.assertNotIn(
            "CONFIDENTIAL INTERNAL PAYMENT NOTE",
            page_content,
        )

    def test_customer_response_uses_private_no_store_headers(self):

        response = self.get_payment_summary()

        self.assertEqual(response.status_code, 200)

        cache_control = response.get("Cache-Control", "").lower()

        self.assertIn("private", cache_control)
        self.assertIn("no-store", cache_control)
