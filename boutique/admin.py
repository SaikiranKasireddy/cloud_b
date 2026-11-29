
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.html import format_html
from django.forms.models import BaseInlineFormSet
from .services.payment_service import record_transaction
from django.db import transaction
from .services.notification_service import (
    notify_order_status_change,
)

from .models import (
    Service,
    ServiceQuestion,
    CustomerRequest,
    CustomerAnswer,
    CustomerAttachment,
    ProductionTask,
    Quotation,
    QuotationItem,
    Order,
    Payment,
)

from .services.quotation_service import (
    QuotationError,
    build_customer_url,
    send_quotation,
)


# ==================================================
# SERVICE ADMINISTRATION
# ==================================================

class ServiceQuestionInline(admin.TabularInline):
    model = ServiceQuestion
    extra = 1

    fields = (
        "question",
        "question_type",
        "options",
        "required",
        "active",
        "display_order",
    )


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "starting_price",
        "active",
        "created_at",
    )

    list_filter = ("active",)

    search_fields = (
        "name",
        "description",
    )

    list_editable = (
        "starting_price",
        "active",
    )

    inlines = [ServiceQuestionInline]


# ==================================================
# CUSTOMER REQUEST ADMINISTRATION
# ==================================================

class CustomerAnswerInline(admin.TabularInline):
    model = CustomerAnswer
    extra = 0
    can_delete = False

    fields = (
        "question",
        "answer",
    )

    readonly_fields = (
        "question",
        "answer",
    )


class CustomerAttachmentInline(admin.TabularInline):
    model = CustomerAttachment
    extra = 0

    fields = (
        "image_preview",
        "image",
        "uploaded_at",
    )

    readonly_fields = (
        "image_preview",
        "uploaded_at",
    )

    def image_preview(self, obj):
        if obj and obj.image:
            return format_html(
                '<a href="{}" target="_blank">'
                '<img src="{}" '
                'style="height:100px; width:auto; '
                'max-width:150px; object-fit:contain;" />'
                '</a>',
                obj.image.url,
                obj.image.url,
            )

        return "No image uploaded"

    image_preview.short_description = "Reference Preview"


# ==================================================
# PRODUCTION TASK VALIDATION
# ==================================================

class ProductionTaskAdminForm(forms.ModelForm):

    class Meta:
        model = ProductionTask
        fields = "__all__"

    def clean_customer_request(self):
        customer_request = self.cleaned_data.get(
            "customer_request"
        )

        if customer_request is None:
            return customer_request

        is_new_task = self.instance._state.adding

        request_changed = (
            "customer_request" in self.changed_data
        )

        if (
            customer_request.status != "confirmed"
            and (is_new_task or request_changed)
        ):
            raise ValidationError(
                "Production tasks can only be created or "
                "assigned to confirmed customer requests."
            )

        return customer_request


class ProductionTaskInline(admin.TabularInline):
    model = ProductionTask
    extra = 1
    form = ProductionTaskAdminForm

    fields = (
        "task_name",
        "assigned_to",
        "status",
        "start_date",
        "due_date",
        "notes",
    )

    def has_add_permission(self, request, obj=None):
        if obj is None or obj.status != "confirmed":
            return False

        return super().has_add_permission(request, obj)


@admin.register(CustomerRequest)
class CustomerRequestAdmin(admin.ModelAdmin):

    list_display = (
        "customer_name",
        "phone",
        "service",
        "status",
        "created_at",
    )

    list_filter = (
        "status",
        "service",
        "created_at",
    )

    search_fields = (
        "customer_name",
        "phone",
        "email",
    )

    readonly_fields = ("created_at",)

    inlines = [
        CustomerAnswerInline,
        CustomerAttachmentInline,
        ProductionTaskInline,
    ]


@admin.register(ServiceQuestion)
class ServiceQuestionAdmin(admin.ModelAdmin):

    list_display = (
        "question",
        "service",
        "question_type",
        "required",
        "active",
        "display_order",
    )

    list_filter = (
        "service",
        "question_type",
        "active",
    )

    search_fields = ("question",)


# ==================================================
# QUOTATION ADMINISTRATION
# ==================================================

LOCKED_STATUSES = (
    "sent",
    "accepted",
    "rejected",
    "expired",
)


class QuotationItemInline(admin.TabularInline):
    model = QuotationItem
    extra = 1

    fields = (
        "description",
        "quantity",
        "unit_price",
    )

    def _locked(self, obj):
        return (
            obj is not None
            and obj.status in LOCKED_STATUSES
        )

    def has_change_permission(self, request, obj=None):
        return (
            not self._locked(obj)
            and super().has_change_permission(request, obj)
        )

    def has_add_permission(self, request, obj=None):
        return (
            not self._locked(obj)
            and super().has_add_permission(request, obj)
        )

    def has_delete_permission(self, request, obj=None):
        return (
            not self._locked(obj)
            and super().has_delete_permission(request, obj)
        )


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):

    list_display = (
        "display_number",
        "customer_request",
        "version",
        "status",
        "created_at",
    )

    list_filter = (
        "status",
        "created_at",
    )

    search_fields = (
        "customer_request__customer_name",
        "customer_request__phone",
    )

    inlines = [QuotationItemInline]

    readonly_fields = (
        "quotation_number",
        "created_at",
        "approved_at",
        "sent_at",
        "customer_responded_at",
        "customer_decision_notes",
        "last_delivery_error",
        "customer_link_display",
        "subtotal_display",
        "taxable_amount_display",
        "tax_amount_display",
        "total_amount_display",
    )

    fields = (
        "customer_request",
        "quotation_number",
        "version",
        "status",
        "discount_amount",
        "tax_rate",
        "validity_days",
        "notes",
        "subtotal_display",
        "taxable_amount_display",
        "tax_amount_display",
        "total_amount_display",
        "customer_link_display",
        "last_delivery_error",
        "customer_decision_notes",
        "created_at",
        "approved_at",
        "sent_at",
        "customer_responded_at",
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(
            super().get_readonly_fields(request, obj)
        )

        if obj is not None and obj.status in LOCKED_STATUSES:
            readonly += [
                "customer_request",
                "status",
                "discount_amount",
                "tax_rate",
                "validity_days",
                "notes",
                "version",
            ]

        return readonly

    @admin.display(description="Customer link")
    def customer_link_display(self, obj):
        if (
            not obj.pk
            or obj.status not in (
                "approved",
                "sent",
                "accepted",
                "rejected",
            )
        ):
            return "Available after owner approval"

        return build_customer_url(obj)

    @admin.display(description="Subtotal")
    def subtotal_display(self, obj):
        return obj.subtotal if obj.pk else 0

    @admin.display(description="Taxable Amount")
    def taxable_amount_display(self, obj):
        return obj.taxable_amount if obj.pk else 0

    @admin.display(description="Tax Amount")
    def tax_amount_display(self, obj):
        return obj.tax_amount if obj.pk else 0

    @admin.display(description="Final Quotation")
    def total_amount_display(self, obj):
        return obj.total_amount if obj.pk else 0

    actions = [
        "approve_quotations",
        "send_to_customer",
    ]

    @admin.action(description="Approve selected quotations")
    def approve_quotations(self, request, queryset):

        eligible_ids = list(
            queryset.filter(
                status="pending_approval",
                items__isnull=False,
            )
            .values_list("pk", flat=True)
            .distinct()
        )

        count = Quotation.objects.filter(
            pk__in=eligible_ids
        ).update(
            status="approved",
            approved_at=timezone.now(),
        )

        self.message_user(
            request,
            f"{count} quotation(s) approved successfully.",
        )

    @admin.action(
        description="Email approved quotations to customers"
    )
    def send_to_customer(self, request, queryset):

        sent = 0

        for quotation in queryset:
            try:
                send_quotation(quotation.pk)
                sent += 1

            except QuotationError as exc:
                self.message_user(
                    request,
                    f"{quotation.display_number}: {exc}",
                    level=messages.ERROR,
                )

        if sent:
            self.message_user(
                request,
                f"{sent} quotation(s) emailed.",
            )


# ==================================================
# PRODUCTION TASK ADMINISTRATION
# ==================================================

@admin.register(ProductionTask)
class ProductionTaskAdmin(admin.ModelAdmin):

    form = ProductionTaskAdminForm

    list_display = (
        "customer_request",
        "task_name",
        "assigned_to",
        "status",
        "due_date",
        "completed_at",
    )

    list_filter = (
        "status",
        "due_date",
    )

    search_fields = (
        "task_name",
        "assigned_to",
        "customer_request__customer_name",
    )

    list_editable = (
        "status",
        "assigned_to",
    )



# ==================================================
# PAYMENT INLINE FORM
# ==================================================

class PaymentInlineForm(forms.ModelForm):

    class Meta:
        model = Payment
        fields = (
            "transaction_type",
            "amount",
            "payment_method",
            "status",
            "transaction_reference",
            "payment_date",
            "notes",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Existing transactions are immutable.
        if self.instance and self.instance.pk:
            for field in self.fields.values():
                field.disabled = True


# ==================================================
# PAYMENT INLINE FORMSET
# ==================================================

class PaymentInlineFormSet(BaseInlineFormSet):

    def save_new(self, form, commit=True):

        if not commit:
            raise NotImplementedError(
                "Payment transactions must use the payment service."
            )

        data = form.cleaned_data

        return record_transaction(
            order_id=self.instance.pk,
            transaction_type=data["transaction_type"],
            amount=data["amount"],
            payment_method=data["payment_method"],
            status=data["status"],
            transaction_reference=data.get(
                "transaction_reference", ""
            ),
            payment_date=data.get("payment_date"),
            notes=data.get("notes", ""),
        )

    def save_existing(self, form, obj, commit=True):
        # Existing payment records cannot be edited.
        return obj


# ==================================================
# PAYMENT INLINE
# ==================================================

class PaymentInline(admin.TabularInline):

    model = Payment
    form = PaymentInlineForm
    formset = PaymentInlineFormSet

    extra = 1
    can_delete = False

    fields = (
        "transaction_type",
        "amount",
        "payment_method",
        "status",
        "transaction_reference",
        "payment_date",
        "notes",
        "created_at",
    )

    readonly_fields = ("created_at",)


# ==================================================
# ORDER ADMINISTRATION
# ==================================================

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):

    list_display = (
        "order_number",
        "customer_name",
        "service_name",
        "status",
        "priority",
        "agreed_amount",
        "total_paid_display",
        "balance_due_display",
        "payment_status_display",
        "expected_delivery_date",
        "created_at",
    )

    list_filter = (
        "status",
        "priority",
        "created_at",
        "expected_delivery_date",
    )

    search_fields = (
        "order_number",
        "customer_request__customer_name",
        "customer_request__phone",
        "customer_request__email",
    )

    readonly_fields = (
        "order_number",
        "customer_request",
        "quotation",
        "agreed_amount",
        "created_at",
        "updated_at",
    )

    fields = (
        "order_number",
        "customer_request",
        "quotation",
        "status",
        "priority",
        "agreed_amount",
        "expected_delivery_date",
        "actual_delivery_date",
        "notes",
        "created_at",
        "updated_at",
    )

    inlines = [PaymentInline]

    date_hierarchy = "created_at"

    list_per_page = 25

    ordering = ("-created_at",)

    list_select_related = (
        "customer_request",
        "customer_request__service",
        "quotation",
    )

    def save_model(self, request, obj, form, change):
        """
        Save the order and notify the customer only when
        an existing order's status has actually changed.
        """

        old_status = None

        if change and obj.pk:
            old_status = (
                Order.objects
                .filter(pk=obj.pk)
                .values_list("status", flat=True)
                .first()
            )

        # Save the order normally.
        super().save_model(request, obj, form, change)

        # Do not notify when creating a new order.
        if old_status is None:
            return

        # Do not notify when the status remains unchanged.
        if old_status == obj.status:
            return

        order_id = obj.pk
        new_status = obj.status

        # Send notification only after the transaction commits.
        transaction.on_commit(
            lambda oid=order_id,
                 previous=old_status,
                 current=new_status:
                notify_order_status_change(
                    Order.objects.select_related(
                        "customer_request",
                        "customer_request__service",
                    ).get(pk=oid),
                    previous,
                    current,
                )
        )

    @admin.display(description="Customer")
    def customer_name(self, obj):
        return obj.customer_request.customer_name

    @admin.display(description="Service")
    def service_name(self, obj):
        return obj.customer_request.service.name

    @admin.display(description="Total Paid")
    def total_paid_display(self, obj):
        return obj.total_paid

    @admin.display(description="Balance Due")
    def balance_due_display(self, obj):
        return obj.balance_due

    @admin.display(description="Payment Status")
    def payment_status_display(self, obj):
        return obj.payment_status
