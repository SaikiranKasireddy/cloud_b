from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings

from boutique.models import CustomerRequest, Service
from boutique.services.notification_service import (
    send_notification_email,
    notify_new_customer_request,
    notify_payment_recorded,
)
from boutique.models import (
    CustomerRequest,
    Service,
    Quotation,
    Order,
)
from boutique.services.payment_service import record_transaction

@override_settings(
    MAILERS={
        "default": {
            "BACKEND": "django.core.mail.backends.locmem.EmailBackend"
        }
    },
    DEFAULT_FROM_EMAIL="Cloud Boutique <test@example.com>",
)
class NotificationEmailTests(TestCase):

    def test_notification_email_sends_successfully(self):
        result = send_notification_email(
            subject="Test notification",
            message="This is a test.",
            recipients=["owner@example.com"],
        )

        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["owner@example.com"],
        )

    def test_empty_recipients_skip_email(self):
        result = send_notification_email(
            subject="Test",
            message="Test",
            recipients=[],
        )

        self.assertFalse(result)
        self.assertEqual(len(mail.outbox), 0)

    def test_blank_recipients_are_removed(self):
        result = send_notification_email(
            subject="Test",
            message="Test",
            recipients=["", "owner@example.com", "  "],
        )

        self.assertTrue(result)
        self.assertEqual(
            mail.outbox[0].to,
            ["owner@example.com"],
        )

    @mock.patch(
        "boutique.services.notification_service.EmailMessage.send",
        side_effect=OSError("SMTP unavailable"),
    )
    def test_email_failure_returns_false(self, mocked_send):
        result = send_notification_email(
            subject="Test",
            message="Test",
            recipients=["owner@example.com"],
        )

        self.assertFalse(result)
        mocked_send.assert_called_once()


@override_settings(
    MAILERS={
        "default": {
            "BACKEND": "django.core.mail.backends.locmem.EmailBackend"
        }
    },
    DEFAULT_FROM_EMAIL="Cloud Boutique <test@example.com>",
    BUSINESS_EMAIL="owner@example.com",
)
class NewCustomerRequestNotificationTests(TestCase):

    def setUp(self):
        self.service = Service.objects.create(
            name="Blouse Stitching",
            description="Test service",
            starting_price="500.00",
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Test Customer",
            phone="9999999999",
            email="customer@example.com",
            service=self.service,
        )

    def test_owner_receives_new_request_notification(self):
        result = notify_new_customer_request(
            self.customer_request
        )

        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)

        email = mail.outbox[0]

        self.assertEqual(
            email.to,
            ["owner@example.com"],
        )
        self.assertIn(
            str(self.customer_request.pk),
            email.subject,
        )
        self.assertIn(
            "Test Customer",
            email.body,
        )
        self.assertIn(
            "Blouse Stitching",
            email.body,
        )

    @override_settings(BUSINESS_EMAIL="")
    def test_missing_owner_email_skips_notification(self):
        result = notify_new_customer_request(
            self.customer_request
        )

        self.assertFalse(result)
        self.assertEqual(len(mail.outbox), 0)

    @mock.patch(
        "boutique.services.notification_service.EmailMessage.send",
        side_effect=OSError("SMTP unavailable"),
    )
    def test_email_failure_does_not_raise_exception(self, mocked_send):
        result = notify_new_customer_request(
            self.customer_request
        )

        self.assertFalse(result)
        mocked_send.assert_called_once()

@override_settings(
    MAILERS={
        "default": {
            "BACKEND": "django.core.mail.backends.locmem.EmailBackend"
        }
    },
    DEFAULT_FROM_EMAIL="Cloud Boutique <test@example.com>",
    BUSINESS_EMAIL="owner@example.com",
    CURRENCY_SYMBOL="₹",
)
class PaymentNotificationTests(TestCase):

    def setUp(self):
        self.service = Service.objects.create(
            name="Blouse Stitching",
            description="Payment notification testing",
            starting_price="500.00",
        )

        self.customer_request = CustomerRequest.objects.create(
            customer_name="Test Customer",
            phone="9999999999",
            email="customer@example.com",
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
            agreed_amount="500.00",
        )

    def create_transaction(self, transaction_type="payment",
                           status="completed", amount="100.00"):

        with self.captureOnCommitCallbacks(execute=True):
            payment = record_transaction(
                order_id=self.order.pk,
                transaction_type=transaction_type,
                amount=amount,
                payment_method="upi",
                status=status,
                transaction_reference="TEST-REF-001",
                notes="INTERNAL NOTE - DO NOT EMAIL",
            )

        return payment

    def test_completed_payment_notifies_customer_and_owner(self):
        payment = self.create_transaction()

        self.assertEqual(len(mail.outbox), 2)

        recipients = [
            email.to[0]
            for email in mail.outbox
        ]

        self.assertIn("customer@example.com", recipients)
        self.assertIn("owner@example.com", recipients)

        for email in mail.outbox:
            self.assertIn(self.order.order_number, email.body)
            self.assertIn("100.00", email.body)
            self.assertIn("UPI", email.body)
            self.assertIn("TEST-REF-001", email.body)
            self.assertNotIn("INTERNAL NOTE", email.body)

    def test_completed_refund_sends_refund_notification(self):
        self.create_transaction(
            transaction_type="payment",
            amount="100.00",
        )

        mail.outbox.clear()

        self.create_transaction(
            transaction_type="refund",
            amount="25.00",
        )

        self.assertEqual(len(mail.outbox), 2)

        for email in mail.outbox:
            self.assertIn("Refund", email.subject)
            self.assertIn("25.00", email.body)
            self.assertIn(self.order.order_number, email.body)

    def test_pending_transaction_sends_no_notification(self):
        self.create_transaction(status="pending")

        self.assertEqual(len(mail.outbox), 0)

    def test_failed_transaction_sends_no_notification(self):
        self.create_transaction(status="failed")

        self.assertEqual(len(mail.outbox), 0)

    @mock.patch(
        "boutique.services.notification_service.EmailMessage.send",
        side_effect=OSError("SMTP unavailable"),
    )
    def test_email_failure_does_not_interrupt_payment_recording(
        self,
        mocked_send,
    ):
        payment = self.create_transaction()

        payment.refresh_from_db()

        self.assertEqual(payment.status, "completed")
        self.assertEqual(mocked_send.call_count, 2)

    