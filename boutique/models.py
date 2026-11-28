from django.db import models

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