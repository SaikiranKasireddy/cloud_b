
from django.contrib import admin
from django.test import RequestFactory, override_settings

from boutique.models import Order
from boutique.admin import OrderAdmin

from .test_payment import PaymentTestBase
from django.core import mail


LOCMEM = {
    "default": {
        "BACKEND": "django.core.mail.backends.locmem.EmailBackend"
    }
}


@override_settings(
    MAILERS=LOCMEM,
    DEFAULT_FROM_EMAIL="Cloud Boutique <test@example.com>",
)
class OrderStatusNotificationTests(PaymentTestBase):

    def setUp(self):
        super().setUp()

        self.request_factory = RequestFactory()
        self.order_admin = OrderAdmin(Order, admin.site)

    def update_order_status(self, new_status):
        self.order.status = new_status

        request = self.request_factory.post("/admin/")
        
        with self.captureOnCommitCallbacks(execute=True):
            self.order_admin.save_model(
                request,
                self.order,
                None,
                True,
            )

        self.order.refresh_from_db()

    def test_status_change_sends_customer_email(self):
        self.update_order_status("in_progress")

        self.assertEqual(self.order.status, "in_progress")
        self.assertEqual(len(mail.outbox), 1)

        email = mail.outbox[0]

        self.assertEqual(
            email.to,
            ["paymenttest@example.com"],
        )
        self.assertIn("Order Status Updated", email.subject)
        self.assertIn(self.order.order_number, email.body)

    def test_ready_status_sends_special_notification(self):
        self.update_order_status("ready")

        from django.core import mail

        self.assertEqual(len(mail.outbox), 1)

        email = mail.outbox[0]

        self.assertEqual(
            email.to,
            ["paymenttest@example.com"],
        )
        self.assertIn("Ready", email.subject)
        self.assertIn(self.order.order_number, email.body)

    def test_notes_change_without_status_change_sends_no_email(self):
        self.order.notes = "Updated production notes"

        request = self.request_factory.post("/admin/")

        with self.captureOnCommitCallbacks(execute=True):
            self.order_admin.save_model(
                request,
                self.order,
                None,
                True,
            )

        from django.core import mail

        self.assertEqual(len(mail.outbox), 0)

        self.order.refresh_from_db()
        self.assertEqual(
            self.order.notes,
            "Updated production notes",
        )

    def test_missing_customer_email_does_not_interrupt_order_update(self):
        self.customer_request.email = ""
        self.customer_request.save(update_fields=["email"])

        self.update_order_status("in_progress")

        from django.core import mail

        self.assertEqual(self.order.status, "in_progress")
        self.assertEqual(len(mail.outbox), 0)
