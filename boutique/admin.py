
from django.contrib import admin
from .models import (
    Service,
    ServiceQuestion,
    CustomerRequest,
    CustomerAnswer,
)
from .models import CustomerAttachment
from django.utils import timezone
from .models import Quotation, QuotationItem


class CustomerAttachmentInline(admin.TabularInline):

    model = CustomerAttachment

    extra = 0

    fields = (
        'image',
        'uploaded_at',
    )

    readonly_fields = ('uploaded_at',)


class ServiceQuestionInline(admin.TabularInline):
    model = ServiceQuestion
    extra = 1
    fields = (
        'question',
        'question_type',
        'options',
        'required',
        'active',
        'display_order',
    )


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'starting_price',
        'active',
        'created_at',
    )

    list_filter = ('active',)
    search_fields = ('name', 'description')
    list_editable = ('starting_price', 'active',)

    inlines = [ServiceQuestionInline]


class CustomerAnswerInline(admin.TabularInline):
    model = CustomerAnswer
    extra = 0
    can_delete = False

    fields = ('question', 'answer')
    readonly_fields = ('question', 'answer')


@admin.register(CustomerRequest)
class CustomerRequestAdmin(admin.ModelAdmin):
    list_display = (
        'customer_name',
        'phone',
        'service',
        'status',
        'created_at',
    )

    list_filter = ('status', 'service', 'created_at')

    search_fields = (
        'customer_name',
        'phone',
        'email',
    )

    readonly_fields = ('created_at',)

    inlines = [
    CustomerAnswerInline,
    CustomerAttachmentInline,
]

@admin.register(ServiceQuestion)
class ServiceQuestionAdmin(admin.ModelAdmin):
    list_display = (
        'question',
        'service',
        'question_type',
        'required',
        'active',
        'display_order',
    )

    list_filter = (
        'service',
        'question_type',
        'active',
    )

    search_fields = ('question',)

from .models import CustomerAttachment

class CustomerAttachmentInline(admin.TabularInline):

    model = CustomerAttachment

    extra = 0

    fields = (
        'image',
        'uploaded_at',
    )

    readonly_fields = ('uploaded_at',)


class QuotationItemInline(admin.TabularInline):

    model = QuotationItem
    extra = 1

    fields = (
        'description',
        'quantity',
        'unit_price',
    )


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):

    list_display = (
        'quotation_number',
        'customer_request',
        'version',
        'status',
        'created_at',
    )

    list_filter = (
        'status',
        'created_at',
    )

    search_fields = (
        'customer_request__customer_name',
        'customer_request__phone',
    )

    inlines = [QuotationItemInline]

    readonly_fields = (
        'quotation_number',
        'created_at',
        'approved_at',
        'sent_at',
        'customer_responded_at',
        'subtotal_display',
        'taxable_amount_display',
        'tax_amount_display',
        'total_amount_display',
    )

    fields = (
        'customer_request',
        'quotation_number',
        'version',
        'status',
        'discount_amount',
        'tax_rate',
        'validity_days',
        'notes',
        'subtotal_display',
        'taxable_amount_display',
        'tax_amount_display',
        'total_amount_display',
        'created_at',
        'approved_at',
        'sent_at',
        'customer_responded_at',
    )

    @admin.display(description='Subtotal')
    def subtotal_display(self, obj):
        return obj.subtotal if obj.pk else 0

    @admin.display(description='Taxable Amount')
    def taxable_amount_display(self, obj):
        return obj.taxable_amount if obj.pk else 0

    @admin.display(description='Tax Amount')
    def tax_amount_display(self, obj):
        return obj.tax_amount if obj.pk else 0

    @admin.display(description='Final Quotation')
    def total_amount_display(self, obj):
        return obj.total_amount if obj.pk else 0

    actions = [
        'approve_quotations',
    ]

    @admin.action(description='Approve selected quotations')
    def approve_quotations(self, request, queryset):

        eligible = queryset.filter(
            status='pending_approval'
        )

        count = eligible.update(
            status='approved',
            approved_at=timezone.now()
        )

        self.message_user(
            request,
            f'{count} quotation(s) approved successfully.'
        )
