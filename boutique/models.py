from django.db import models
from django.core.exceptions import ValidationError

class Service(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField()
    starting_price = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )
    image_url = models.URLField(blank=True)
    active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class ServiceQuestion(models.Model):

    QUESTION_TYPES = [
        ('text', 'Short Text'),
        ('textarea', 'Long Text'),
        ('select', 'Dropdown'),
        ('number', 'Number'),
    ]

    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name='questions'
    )

    question = models.CharField(max_length=200)

    question_type = models.CharField(
        max_length=20,
        choices=QUESTION_TYPES,
        default='text'
    )

    options = models.JSONField(default=list, blank=True)

    required = models.BooleanField(default=True)

    active = models.BooleanField(default=True)

    display_order = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.service.name} - {self.question}"

    class Meta:
        ordering = ['display_order']


class CustomerRequest(models.Model):

    STATUS_CHOICES = [
        ('submitted', 'Submitted'),
        ('review', 'Pending Review'),
        ('quoted', 'Quote Sent'),
        ('confirmed', 'Confirmed'),
        ('progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    customer_name = models.CharField(max_length=150)

    phone = models.CharField(max_length=20)

    email = models.EmailField(blank=True)

    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name='customer_requests'
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='submitted'
    )

    assigned_to = models.CharField(
        max_length=100,
        blank=True
    )

    expected_completion_date = models.DateField(
        null=True,
        blank=True
    )

    actual_completion_date = models.DateField(
        null=True,
        blank=True
    )

    delivery_notes = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.customer_name} - {self.service.name}"


class CustomerAnswer(models.Model):

    customer_request = models.ForeignKey(
        CustomerRequest,
        on_delete=models.CASCADE,
        related_name='answers'
    )

    question = models.ForeignKey(
        ServiceQuestion,
        on_delete=models.PROTECT
    )

    answer = models.TextField()

    def __str__(self):
        return f"{self.question.question}: {self.answer}"


from django.core.validators import FileExtensionValidator


class CustomerAttachment(models.Model):

    customer_request = models.ForeignKey(
        CustomerRequest,
        on_delete=models.CASCADE,
        related_name='attachments'
    )

    image = models.ImageField(
        upload_to='customer_references/%Y/%m/',
        validators=[
            FileExtensionValidator(
                allowed_extensions=['jpg', 'jpeg', 'png', 'webp']
            )
        ]
    )

    uploaded_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return f"Reference image - Request #{self.customer_request.id}"


import uuid
import secrets

from datetime import timedelta
from decimal import Decimal
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator

import secrets


def generate_quotation_token():
    return secrets.token_urlsafe(32)

def generate_order_number():
    year = timezone.localdate().year
    unique_part = uuid.uuid4().hex[:8].upper()
    return f"ORD-{year}-{unique_part}"

class Quotation(models.Model):

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending_approval', 'Pending Owner Approval'),
        ('approved', 'Approved'),
        ('sent', 'Sent to Customer'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
    ]

    
    customer_access_token = models.CharField(
        max_length=64,
        unique=True,
        default=generate_quotation_token,
        editable=False
    )

    customer_decision_notes = models.TextField(blank=True)

    # Set when an email delivery attempt fails; cleared on success.
    last_delivery_error = models.TextField(blank=True, editable=False)

    customer_request = models.ForeignKey(
        CustomerRequest,
        on_delete=models.PROTECT,
        related_name='quotations'
    )

    quotation_number = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False
        
    )

    version = models.PositiveIntegerField(default=1)

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default='draft'
    )

    discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))]
    )

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[
            MinValueValidator(Decimal('0.00'))
        ]
    )

    notes = models.TextField(blank=True)

    validity_days = models.PositiveIntegerField(default=7)

    created_at = models.DateTimeField(auto_now_add=True)

    approved_at = models.DateTimeField(null=True, blank=True)

    sent_at = models.DateTimeField(null=True, blank=True)

    customer_responded_at = models.DateTimeField(
        null=True,
        blank=True
    )

    def __str__(self):
        return f"Quotation {self.display_number}"

    @property
    def display_number(self):
        """Short, human-friendly reference, e.g. QT-1A2B3C4D-v1."""
        return f"QT-{str(self.quotation_number)[:8].upper()}-v{self.version}"

    @property
    def valid_from(self):
        """Validity starts when the quotation was sent (else approved)."""
        return self.sent_at or self.approved_at

    @property
    def valid_until(self):
        start = self.valid_from
        if start is None:
            return None
        return start + timedelta(days=self.validity_days)

    @property
    def is_expired(self):
        until = self.valid_until
        return until is not None and timezone.now() > until

    @property
    def subtotal(self):
        return sum(
            (item.line_total for item in self.items.all()),
            Decimal('0.00')
        )

    @property
    def taxable_amount(self):
        return max(
            Decimal('0.00'),
            self.subtotal - self.discount_amount
        )

    @property
    def tax_amount(self):
        return (
            self.taxable_amount * self.tax_rate / Decimal('100')
        ).quantize(Decimal('0.01'))

    @property
    def total_amount(self):
        return self.taxable_amount + self.tax_amount


class QuotationItem(models.Model):

    quotation = models.ForeignKey(
        Quotation,
        on_delete=models.CASCADE,
        related_name='items'
    )
    

    description = models.CharField(max_length=200)

    quantity = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal('1.00'),
        validators=[MinValueValidator(Decimal('0.01'))]
    )

    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))]
    )

    def __str__(self):
        return self.description

    @property
    def line_total(self):
        return (
            self.quantity * self.unit_price
        ).quantize(Decimal('0.01'))

class ProductionTask(models.Model):

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("in_progress", "In Progress"),
        ("completed", "Completed"),
        ("blocked", "Blocked"),
    ]

    customer_request = models.ForeignKey(
        CustomerRequest,
        on_delete=models.CASCADE,
        related_name="production_tasks"
    )

    task_name = models.CharField(
        max_length=150
    )

    assigned_to = models.CharField(
        max_length=100,
        blank=True
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending"
    )

    start_date = models.DateField(
        null=True,
        blank=True
    )

    due_date = models.DateField(
        null=True,
        blank=True
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    notes = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return (
            f"{self.task_name} - "
            f"Request #{self.customer_request_id}"
        )

# --------------------------------------------------
# Formal Order Management
# --------------------------------------------------

class Order(models.Model):

    STATUS_CHOICES = [
        ("confirmed", "Confirmed"),
        ("in_progress", "In Progress"),
        ("ready", "Ready for Delivery"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
    ]

    PRIORITY_CHOICES = [
        ("normal", "Normal"),
        ("high", "High"),
        ("urgent", "Urgent"),
    ]

    order_number = models.CharField(
        max_length=30,
        unique=True,
        default=generate_order_number,
        editable=False
    )

    customer_request = models.OneToOneField(
        CustomerRequest,
        on_delete=models.PROTECT,
        related_name="order"
    )

    quotation = models.OneToOneField(
        Quotation,
        on_delete=models.PROTECT,
        related_name="order"
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="confirmed"
    )

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY_CHOICES,
        default="normal"
    )

    agreed_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00"))
        ]
    )

    expected_delivery_date = models.DateField(
        null=True,
        blank=True
    )

    actual_delivery_date = models.DateField(
        null=True,
        blank=True
    )

    notes = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return (
            f"{self.order_number} - "
            f"{self.customer_request.customer_name}"
        )

    @property
    def customer_name(self):
        return self.customer_request.customer_name

    @property
    def service_name(self):
        return self.customer_request.service.name

    @property
    def total_paid(self):
        return self.payments.filter(
            transaction_type="payment",
            status="completed"
        ).aggregate(
            total=models.Sum("amount")
        )["total"] or Decimal("0.00")


    @property
    def total_refunded(self):
        return self.payments.filter(
            transaction_type="refund",
            status="completed"
        ).aggregate(
            total=models.Sum("amount")
        )["total"] or Decimal("0.00")


    @property
    def net_paid(self):
        return self.total_paid - self.total_refunded


    @property
    def balance_due(self):
        return max(
            Decimal("0.00"),
            self.agreed_amount - self.net_paid
        )


    @property
    def payment_status(self):
        if self.net_paid <= Decimal("0.00"):
            return "Unpaid"

        if self.net_paid < self.agreed_amount:
            return "Partially Paid"

        return "Paid"

    class Meta:
        ordering = ["-created_at"]


class Payment(models.Model):

    TRANSACTION_TYPES = [
        ("payment", "Payment"),
        ("refund", "Refund"),
    ]

    PAYMENT_METHODS = [
        ("cash", "Cash"),
        ("upi", "UPI"),
        ("bank_transfer", "Bank Transfer"),
        ("card", "Card"),
        ("other", "Other"),
    ]

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]

    order = models.ForeignKey(
        Order,
        on_delete=models.PROTECT,
        related_name="payments"
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=TRANSACTION_TYPES,
        default="payment"
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.01"))
        ]
    )

    payment_method = models.CharField(
        max_length=30,
        choices=PAYMENT_METHODS,
        default="upi"
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="completed"
    )

    transaction_reference = models.CharField(
        max_length=150,
        blank=True
    )

    payment_date = models.DateTimeField(
        default=timezone.now
    )

    notes = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return (
            f"{self.get_transaction_type_display()} - "
            f"{self.order.order_number} - "
            f"{self.amount}"
        )

    def clean(self):
        super().clean()

        if not self.order_id or not self.amount:
            return

        if self.amount <= Decimal("0.00"):
            raise ValidationError({
                "amount": "Transaction amount must be greater than zero."
            })

        if self.status != "completed":
            return

        other_transactions = Payment.objects.filter(
            order_id=self.order_id,
            status="completed"
        ).exclude(pk=self.pk)

        existing_payments = (
            other_transactions.filter(
                transaction_type="payment"
            ).aggregate(
                total=models.Sum("amount")
            )["total"] or Decimal("0.00")
        )

        existing_refunds = (
            other_transactions.filter(
                transaction_type="refund"
            ).aggregate(
                total=models.Sum("amount")
            )["total"] or Decimal("0.00")
        )

        if self.transaction_type == "payment":

            net_collected = existing_payments - existing_refunds

            if net_collected + self.amount > self.order.agreed_amount:
                raise ValidationError({
                    "amount": (
                        "This payment exceeds the remaining "
                        "order amount."
                    )
                })

        elif self.transaction_type == "refund":

            refundable_amount = (
                existing_payments - existing_refunds
            )

            if self.amount > refundable_amount:
                raise ValidationError({
                    "amount": (
                        "Refund cannot exceed the available "
                        "completed payment amount."
                    )
                })

    class Meta:
        ordering = ["-payment_date", "-created_at"]
        verbose_name = "Payment"
        verbose_name_plural = "Payments"


class IntegrationEvent(models.Model):

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("processing", "Processing"),
        ("delivered", "Delivered"),
        ("failed", "Failed"),
    ]

    event_id = models.UUIDField(
        unique=True,
        editable=False
    )

    event_type = models.CharField(
        max_length=100
    )

    payload = models.JSONField(
        default=dict
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending"
    )

    attempts = models.PositiveIntegerField(
        default=0
    )

    next_retry_at = models.DateTimeField(
        null=True,
        blank=True
    )

    last_error = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    delivered_at = models.DateTimeField(
        null=True,
        blank=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["status", "next_retry_at"],
                name="integration_retry_idx"
            ),
        ]

    def __str__(self):
        return f"{self.event_type} - {self.status}"
