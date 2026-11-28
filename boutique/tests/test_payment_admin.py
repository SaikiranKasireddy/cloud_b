
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from boutique.models import Payment

from .test_payment import PaymentTestBase


class PaymentAdminTests(PaymentTestBase):

    def setUp(self):
        super().setUp()

        User = get_user_model()

        self.admin_user = User.objects.create_superuser(
            username="paymentadmin",
            email="paymentadmin@example.com",
            password="TestAdminPassword123!",
        )

        self.client = Client()
        self.client.force_login(self.admin_user)

        self.change_url = reverse(
            "admin:boutique_order_change",
            args=[self.order.pk],
        )

    def get_inline_prefix(self):
        response = self.client.get(self.change_url)

        self.assertEqual(response.status_code, 200)

        inline_admin_formset = response.context[
            "inline_admin_formsets"
        ][0]

        return (
            inline_admin_formset.formset.prefix,
            inline_admin_formset.formset,
        )

    def build_order_post_data(self, prefix, total_forms, initial_forms):
        data = {
            "status": self.order.status,
            "priority": self.order.priority,
            "expected_delivery_date": "",
            "actual_delivery_date": "",
            "notes": self.order.notes or "",
            f"{prefix}-TOTAL_FORMS": str(total_forms),
            f"{prefix}-INITIAL_FORMS": str(initial_forms),
            f"{prefix}-MIN_NUM_FORMS": "0",
            f"{prefix}-MAX_NUM_FORMS": "1000",
        }

        return data

    def add_payment_fields(
        self,
        data,
        prefix,
        index,
        amount,
        transaction_type="payment",
        status="completed",
    ):
        row = f"{prefix}-{index}"

        data.update({
            f"{row}-transaction_type": transaction_type,
            f"{row}-amount": str(amount),
            f"{row}-payment_method": "upi",
            f"{row}-status": status,
            f"{row}-transaction_reference": "TEST-PAY-001",
            f"{row}-payment_date_0": "2026-11-29",
            f"{row}-payment_date_1": "03:15:00",
            f"{row}-notes": "Admin integration test",
            f"{row}-order": str(self.order.pk),
        })

    def test_admin_can_add_payment_through_order_inline(self):
        prefix, formset = self.get_inline_prefix()

        self.assertEqual(formset.total_form_count(), 1)

        data = self.build_order_post_data(
            prefix,
            total_forms=1,
            initial_forms=0,
        )

        self.add_payment_fields(
            data,
            prefix,
            index=0,
            amount="100.00",
        )

        response = self.client.post(self.change_url, data)

        if response.status_code != 302:
            print("\n--- ORDER FORM ERRORS ---")
            print(response.context["adminform"].form.errors)

            print("\n--- INLINE FORMSET ERRORS ---")
            for inline in response.context["inline_admin_formsets"]:
                print(inline.formset.errors)
                print("Non-form errors:", inline.formset.non_form_errors())

        self.assertEqual(response.status_code, 302)

        payment = Payment.objects.get(
            order=self.order,
            transaction_reference="TEST-PAY-001",
        )

        self.assertEqual(payment.amount, Decimal("100.00"))
        self.assertEqual(payment.status, "completed")

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.total_paid,
            Decimal("100.00"),
        )

        self.assertEqual(
            self.order.balance_due,
            Decimal("162.50"),
        )

    def test_existing_payment_fields_are_disabled(self):
        payment = self.create_payment("100.00")

        prefix, formset = self.get_inline_prefix()

        existing_form = formset.forms[0]

        for field_name in (
            "transaction_type",
            "amount",
            "payment_method",
            "status",
            "transaction_reference",
            "payment_date",
            "notes",
        ):
            self.assertTrue(
                existing_form.fields[field_name].disabled,
                msg=f"{field_name} should be disabled",
            )

    
    def test_existing_payment_cannot_be_modified_through_admin(self):
        payment = self.create_payment("100.00")

        prefix, formset = self.get_inline_prefix()

        data = self.build_order_post_data(
            prefix,
            total_forms=1,
            initial_forms=1,
        )

        row = f"{prefix}-0"

        # Attempt to modify the existing payment.
        data.update({
            f"{row}-id": str(payment.pk),
            f"{row}-order": str(self.order.pk),
            f"{row}-transaction_type": "payment",
            f"{row}-amount": "200.00",
            f"{row}-payment_method": "cash",
            f"{row}-status": "completed",
            f"{row}-transaction_reference": "MODIFIED-REFERENCE",
            f"{row}-payment_date_0": "2026-11-29",
            f"{row}-payment_date_1": "03:15:00",
            f"{row}-notes": "Attempted modification",
        })

    

        data["_save"] = "Save"

        response = self.client.post(self.change_url, data)

        if response.status_code != 302:
            print("\n--- ORDER FORM ERRORS ---")
            print(response.context["adminform"].form.errors)

            print("\n--- INLINE FORMSET ERRORS ---")
            for inline in response.context["inline_admin_formsets"]:
                print(inline.formset.errors)
                print(
                    "Non-form errors:",
                    inline.formset.non_form_errors(),
                )

        self.assertEqual(response.status_code, 302)

        payment.refresh_from_db()

        self.assertEqual(payment.amount, Decimal("100.00"))
        self.assertEqual(
            payment.transaction_reference,
            "",
        )
        self.assertEqual(payment.payment_method, "upi")

    
    def test_payment_inline_does_not_allow_deletion(self):
        self.create_payment("100.00")

        prefix, formset = self.get_inline_prefix()

        self.assertFalse(formset.can_delete)

        for form in formset.forms:
            self.assertNotIn("DELETE", form.fields)

    def test_admin_rejects_overpayment(self):
        self.create_payment("200.00")

        prefix, formset = self.get_inline_prefix()

        data = self.build_order_post_data(
            prefix,
            total_forms=2,
            initial_forms=1,
        )

        # Existing payment.
        existing = Payment.objects.get(order=self.order)
        row = f"{prefix}-0"

        data.update({
            f"{row}-id": str(existing.pk),
            f"{row}-order": str(self.order.pk),
            f"{row}-transaction_type": "payment",
            f"{row}-amount": "200.00",
            f"{row}-payment_method": "upi",
            f"{row}-status": "completed",
            f"{row}-transaction_reference": "",
            f"{row}-payment_date_0": "2026-11-29",
            f"{row}-payment_date_1": "03:15:00",
            f"{row}-notes": "",
        })

        # New payment exceeds the remaining balance of 62.50.
        self.add_payment_fields(
            data,
            prefix,
            index=1,
            amount="100.00",
        )

        response = self.client.post(self.change_url, data)

        # Admin should redisplay the form with validation errors.
        self.assertEqual(response.status_code, 200)

        # The invalid payment must not be saved.
        self.assertEqual(
            Payment.objects.filter(order=self.order).count(),
            1,
        )

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.total_paid,
            Decimal("200.00"),
        )

