
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from boutique.models import (
    Service,
    CustomerRequest,
    Quotation,
    Order,
    Payment,
)


class CustomerPaymentReceiptTests(TestCase):

    def setUp(self):

        self.service = Service.objects.create(
            name="Receipt Test Service",
            description="Receipt testing",
            starting_price=Decimal("262.50"),
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Receipt Test Customer",
            phone="9999999999",
            email="receipt@example.com",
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

    def create_transaction(
        self,
        amount,
        transaction_type="payment",
        status="completed",
    ):

        payment = Payment(
            order=self.order,
            transaction_type=transaction_type,
            amount=Decimal(str(amount)),
            payment_method="upi",
            status=status,
            transaction_reference="TEST-REF-001",
        )

        payment.full_clean()
        payment.save()

        return payment

    def get_receipt_url(self, payment):

        return reverse(
            "customer_payment_receipt_pdf",
            args=[
                self.quotation.customer_access_token,
                payment.id,
            ],
        )

    def test_completed_payment_receipt_downloads_as_pdf(self):

        payment = self.create_transaction("262.50")

        response = self.client.get(
            self.get_receipt_url(payment)
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response["Content-Type"],
            "application/pdf",
        )

        self.assertIn(
            "attachment",
            response["Content-Disposition"],
        )

        self.assertTrue(
            response.content.startswith(b"%PDF")
        )

    def test_completed_refund_receipt_downloads_as_pdf(self):

        self.create_transaction("262.50")

        refund = self.create_transaction(
            "50.00",
            transaction_type="refund",
        )

        response = self.client.get(
            self.get_receipt_url(refund)
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response["Content-Type"],
            "application/pdf",
        )

        self.assertTrue(
            response.content.startswith(b"%PDF")
        )

    def test_pending_transaction_receipt_returns_404(self):

        payment = self.create_transaction(
            "100.00",
            status="pending",
        )

        response = self.client.get(
            self.get_receipt_url(payment)
        )

        self.assertEqual(response.status_code, 404)

    def test_failed_transaction_receipt_returns_404(self):

        payment = self.create_transaction(
            "100.00",
            status="failed",
        )

        response = self.client.get(
            self.get_receipt_url(payment)
        )

        self.assertEqual(response.status_code, 404)

    def test_invalid_token_returns_404(self):

        payment = self.create_transaction("100.00")

        response = self.client.get(
            reverse(
                "customer_payment_receipt_pdf",
                args=[
                    "invalid-customer-token",
                    payment.id,
                ],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_transaction_from_another_order_returns_404(self):

        payment = self.create_transaction("100.00")

        other_request = CustomerRequest.objects.create(
            customer_name="Another Customer",
            phone="8888888888",
            email="another@example.com",
            service=self.service,
            status="confirmed",
        )

        other_quotation = Quotation.objects.create(
            customer_request=other_request,
            status="accepted",
        )

        Order.objects.create(
            customer_request=other_request,
            quotation=other_quotation,
            agreed_amount=Decimal("262.50"),
        )

        response = self.client.get(
            reverse(
                "customer_payment_receipt_pdf",
                args=[
                    other_quotation.customer_access_token,
                    payment.id,
                ],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_receipt_response_uses_private_no_store_headers(self):

        payment = self.create_transaction("100.00")

        response = self.client.get(
            self.get_receipt_url(payment)
        )

        self.assertEqual(response.status_code, 200)

        cache_control = response.get(
            "Cache-Control",
            "",
        ).lower()

        self.assertIn("private", cache_control)
        self.assertIn("no-store", cache_control)
