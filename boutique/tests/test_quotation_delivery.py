from decimal import Decimal
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from boutique.models import (
    CustomerRequest,
    Quotation,
    QuotationItem,
    Service,
    Order,
)
from boutique.pdf_utils import generate_quotation_pdf
from boutique.services.quotation_service import (
    AlreadyRespondedError,
    InvalidDecisionError,
    InvalidOrderStateError,
    SupersededQuotationError,
    QuotationDeliveryError,
    QuotationExpiredError,
    record_customer_response,
    send_quotation,
)
from django.db import transaction

LOCMEM = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}


def make_quotation(status="approved", email="cust@example.com", with_items=True, **kw):
    service = Service.objects.create(name="Blouse", description="d", starting_price=Decimal("500"))
    # Once a quotation has reached the customer, the request is "quoted".
    request_status = "quoted" if status in ("sent", "accepted", "rejected") else "submitted"
    request = CustomerRequest.objects.create(
        customer_name="Asha <b>", phone="9999999999", email=email,
        service=service, status=request_status,
    )
    q = Quotation.objects.create(
        customer_request=request, status=status,
        discount_amount=Decimal("100"), tax_rate=Decimal("5"),
        approved_at=timezone.now(), **kw,
    )
    if with_items:
        QuotationItem.objects.create(quotation=q, description="Silk blouse",
                                     quantity=Decimal("1"), unit_price=Decimal("2500"))
        QuotationItem.objects.create(quotation=q, description="Lining",
                                     quantity=Decimal("2"), unit_price=Decimal("300"))
    return q


class CalculationTests(TestCase):
    def test_totals(self):
        q = make_quotation()
        self.assertEqual(q.subtotal, Decimal("3100.00"))
        self.assertEqual(q.taxable_amount, Decimal("3000.00"))
        self.assertEqual(q.tax_amount, Decimal("150.00"))
        self.assertEqual(q.total_amount, Decimal("3150.00"))


class TokenTests(TestCase):
    def test_tokens_unique_and_long(self):
        a, b = make_quotation(), make_quotation()
        self.assertNotEqual(a.customer_access_token, b.customer_access_token)
        self.assertGreaterEqual(len(a.customer_access_token), 40)


class PdfTests(TestCase):
    def test_pdf_generated_with_hostile_text(self):
        q = make_quotation(notes="<para>& <b>unclosed")
        pdf = generate_quotation_pdf(q)
        self.assertTrue(pdf.startswith(b"%PDF"))


@override_settings(MAILERS=LOCMEM)
class SendTests(TestCase):
    def test_send_marks_sent_after_success(self):
        q = make_quotation()
        send_quotation(q.pk)
        q.refresh_from_db()
        self.assertEqual(q.status, "sent")
        self.assertIsNotNone(q.sent_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(q.customer_access_token, mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].attachments[0][2], "application/pdf")
        q.customer_request.refresh_from_db()
        self.assertEqual(q.customer_request.status, "quoted")

    def test_unapproved_cannot_be_sent(self):
        for status in ("draft", "pending_approval", "rejected"):
            q = make_quotation(status=status)
            with self.assertRaises(QuotationDeliveryError):
                send_quotation(q.pk)
        self.assertEqual(len(mail.outbox), 0)

    def test_missing_email_blocked(self):
        q = make_quotation(email="")
        with self.assertRaises(QuotationDeliveryError):
            send_quotation(q.pk)

    def test_email_failure_keeps_quotation_approved(self):
        q = make_quotation()
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError("smtp down")):
            with self.assertRaises(QuotationDeliveryError):
                send_quotation(q.pk)
        q.refresh_from_db()
        self.assertEqual(q.status, "approved")
        self.assertIsNone(q.sent_at)
        self.assertIn("smtp down", q.last_delivery_error)
        self.assertTrue(Quotation.objects.filter(pk=q.pk).exists())

    def test_resend_keeps_original_sent_at(self):
        q = make_quotation()
        send_quotation(q.pk)
        first = Quotation.objects.get(pk=q.pk).sent_at
        send_quotation(q.pk)
        self.assertEqual(Quotation.objects.get(pk=q.pk).sent_at, first)


class CustomerViewTests(TestCase):
    def url(self, name, q):
        return reverse(name, kwargs={"token": q.customer_access_token})

    def test_view_requires_valid_token(self):
        q = make_quotation(status="sent")
        self.assertEqual(self.client.get(reverse("customer_quotation", kwargs={"token": "nope"})).status_code, 404)
        r = self.client.get(self.url("customer_quotation", q))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Referrer-Policy"], "same-origin")
        self.assertContains(r, "Silk blouse")
        self.assertNotContains(r, "Asha <b>")  # HTML-escaped

    def test_unapproved_quotation_hidden(self):
        for status in ("draft", "pending_approval"):
            q = make_quotation(status=status)
            self.assertEqual(self.client.get(self.url("customer_quotation", q)).status_code, 404)
            self.assertEqual(self.client.get(self.url("customer_quotation_pdf", q)).status_code, 404)

    def test_pdf_download(self):
        q = make_quotation(status="sent")
        r = self.client.get(self.url("customer_quotation_pdf", q))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        r = self.client.get(self.url("customer_quotation_pdf", q) + "?download=1")
        self.assertIn("attachment", r["Content-Disposition"])

    def test_accept_records_response(self):
        q = make_quotation(status="sent")
        r = self.client.post(self.url("customer_quotation_decision", q),
                             {"decision": "accepted", "decision_notes": "  Thanks  "})
        self.assertRedirects(r, self.url("customer_quotation_confirmation", q))
        q.refresh_from_db()
        self.assertEqual(q.status, "accepted")
        self.assertEqual(q.customer_decision_notes, "Thanks")
        self.assertIsNotNone(q.customer_responded_at)
        self.assertContains(self.client.get(self.url("customer_quotation_confirmation", q)), "accepting")

    def test_post_with_same_origin_header_passes_csrf(self):
        from django.test import Client
        q = make_quotation(status="sent")
        c = Client(enforce_csrf_checks=True)
        c.get(self.url("customer_quotation", q))
        token = c.cookies["csrftoken"].value
        r = c.post(self.url("customer_quotation_decision", q),
                   {"decision": "accepted", "csrfmiddlewaretoken": token},
                   HTTP_ORIGIN="http://testserver")
        self.assertEqual(r.status_code, 302)

    def test_never_uses_no_referrer_policy(self):
        # "no-referrer" makes browsers send "Origin: null" and breaks CSRF.
        q = make_quotation(status="sent")
        r = self.client.get(self.url("customer_quotation", q))
        self.assertNotEqual(r["Referrer-Policy"], "no-referrer")

    def test_accept_confirms_request_and_reject_keeps_quoted(self):
        a = make_quotation(status="sent")
        self.client.post(self.url("customer_quotation_decision", a), {"decision": "accepted"})
        a.customer_request.refresh_from_db()
        self.assertEqual(a.customer_request.status, "confirmed")
        b = make_quotation(status="sent")
        self.client.post(self.url("customer_quotation_decision", b), {"decision": "rejected"})
        b.customer_request.refresh_from_db()
        self.assertEqual(b.customer_request.status, "quoted")

    def test_reject(self):
        q = make_quotation(status="sent")
        self.client.post(self.url("customer_quotation_decision", q), {"decision": "rejected"})
        q.refresh_from_db()
        self.assertEqual(q.status, "rejected")

    def test_get_not_allowed_on_decision(self):
        q = make_quotation(status="sent")
        self.assertEqual(self.client.get(self.url("customer_quotation_decision", q)).status_code, 405)

    def test_csrf_enforced(self):
        from django.test import Client
        q = make_quotation(status="sent")
        c = Client(enforce_csrf_checks=True)
        r = c.post(self.url("customer_quotation_decision", q), {"decision": "accepted"})
        self.assertEqual(r.status_code, 403)
        q.refresh_from_db()
        self.assertEqual(q.status, "sent")

    def test_duplicate_response_blocked(self):
        q = make_quotation(status="sent")
        self.client.post(self.url("customer_quotation_decision", q), {"decision": "accepted"})
        first = Quotation.objects.get(pk=q.pk).customer_responded_at
        self.client.post(self.url("customer_quotation_decision", q), {"decision": "rejected"})
        q.refresh_from_db()
        self.assertEqual(q.status, "accepted")
        self.assertEqual(q.customer_responded_at, first)

    def test_prices_cannot_be_changed_by_customer(self):
        q = make_quotation(status="sent")
        self.client.post(self.url("customer_quotation_decision", q),
                         {"decision": "accepted", "discount_amount": "3000", "tax_rate": "0", "unit_price": "1"})
        q.refresh_from_db()
        self.assertEqual(q.total_amount, Decimal("3150.00"))

    def test_expired_quotation_cannot_be_accepted(self):
        q = make_quotation(status="sent", validity_days=7)
        Quotation.objects.filter(pk=q.pk).update(sent_at=timezone.now() - timedelta(days=8))
        self.client.post(self.url("customer_quotation_decision", q), {"decision": "accepted"})
        q.refresh_from_db()
        self.assertEqual(q.status, "expired")

    def test_customer_cannot_use_another_quotations_token(self):
        a, b = make_quotation(status="sent"), make_quotation(status="sent")
        self.client.post(self.url("customer_quotation_decision", a), {"decision": "accepted"})
        b.refresh_from_db()
        self.assertEqual(b.status, "sent")


class ServiceResponseTests(TestCase):
    def test_invalid_decision(self):
        q = make_quotation(status="sent")
        with self.assertRaises(InvalidDecisionError):
            record_customer_response(q.customer_access_token, "approved")

    def test_second_response_raises(self):
        q = make_quotation(status="sent")
        record_customer_response(q.customer_access_token, "accepted")
        with self.assertRaises(AlreadyRespondedError):
            record_customer_response(q.customer_access_token, "accepted")

    def test_expired_raises_and_persists(self):
        q = make_quotation(status="sent")
        Quotation.objects.filter(pk=q.pk).update(sent_at=timezone.now() - timedelta(days=30))
        with self.assertRaises(QuotationExpiredError):
            record_customer_response(q.customer_access_token, "accepted")
        q.refresh_from_db()
        self.assertEqual(q.status, "expired")


class StateGuardTests(TestCase):
    def test_request_not_quoted_blocks_response(self):
        q = make_quotation(status="sent")
        q.customer_request.status = "cancelled"
        q.customer_request.save()
        with self.assertRaises(InvalidOrderStateError):
            record_customer_response(q.customer_access_token, "accepted")
        q.refresh_from_db()
        self.assertEqual(q.status, "sent")

    def test_superseded_quotation_blocked(self):
        q = make_quotation(status="sent")
        Quotation.objects.create(customer_request=q.customer_request, version=2, status="approved")
        with self.assertRaises(SupersededQuotationError):
            record_customer_response(q.customer_access_token, "accepted")
        q.refresh_from_db()
        self.assertEqual(q.status, "sent")

@override_settings(
    MAILERS=LOCMEM,
    BUSINESS_EMAIL="owner@example.com",
    DEFAULT_FROM_EMAIL="Cloud Boutique <test@example.com>",
)
class QuotationDecisionNotificationTests(TestCase):

    def test_acceptance_notifies_owner_with_order_number(self):
        quotation = make_quotation(status="sent")

        with self.captureOnCommitCallbacks(execute=True):
            result = record_customer_response(
                quotation.customer_access_token,
                "accepted",
            )

        order = Order.objects.get(quotation=quotation)

        self.assertEqual(result.status, "accepted")
        self.assertEqual(Order.objects.filter(quotation=quotation).count(), 1)

        self.assertEqual(len(mail.outbox), 1)

        email = mail.outbox[0]

        self.assertEqual(email.to, ["owner@example.com"])
        self.assertIn("Accepted", email.subject)
        self.assertIn(order.order_number, email.body)
        self.assertIn("Asha <b>", email.body)

    def test_rejection_notifies_owner_without_creating_order(self):
        quotation = make_quotation(status="sent")

        with self.captureOnCommitCallbacks(execute=True):
            result = record_customer_response(
                quotation.customer_access_token,
                "rejected",
            )

        self.assertEqual(result.status, "rejected")
        self.assertFalse(
            Order.objects.filter(quotation=quotation).exists()
        )

        self.assertEqual(len(mail.outbox), 1)

        email = mail.outbox[0]

        self.assertEqual(email.to, ["owner@example.com"])
        self.assertIn("Rejected", email.subject)
        self.assertIn(str(quotation.pk), email.body)

    def test_failed_transaction_does_not_send_notification(self):
        quotation = make_quotation(status="sent")

        with self.assertRaises(RuntimeError):
            with self.captureOnCommitCallbacks(execute=True):
                with transaction.atomic():
                    record_customer_response(
                        quotation.customer_access_token,
                        "rejected",
                    )
                    raise RuntimeError("Simulated transaction failure")

        self.assertEqual(len(mail.outbox), 0)

        quotation.refresh_from_db()
        self.assertEqual(quotation.status, "sent")