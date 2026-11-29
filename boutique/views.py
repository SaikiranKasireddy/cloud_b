
from django.shortcuts import render
from .models import Service
from .models import CustomerAttachment
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.http import Http404
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from .models import Quotation
from .pdf_utils import generate_quotation_pdf
from .services.business_info import get_business_info
from .models import ProductionTask
from .services.quotation_service import (RESPONDABLE_STATUSES,QuotationError,record_customer_response,)
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from boutique.pdf_utils import generate_payment_receipt_pdf
from django.db.models import Sum, Count, Q
from django.utils.dateparse import parse_date
from django.shortcuts import get_object_or_404
from .models import Payment, Order
from datetime import date
from django.db.models import (
    Sum,
    Count,
    Q,
    F,
    Value,
    DecimalField,
    ExpressionWrapper,
    Case,
    When,
    CharField,
)
from django.db.models.functions import Coalesce, Greatest
from django.http import HttpResponse
from boutique.services.notification_service import (
    notify_new_customer_request,
)
import csv

def home(request):

    services = Service.objects.filter(
        active=True
    ).order_by('name')

    context = {
        'services': services,
        'boutique_name': 'Cloud Boutique',
        'owner_name': 'Tejasree',
    }

    return render(
        request,
        'boutique/home.html',
        context
    )


from django.shortcuts import render, get_object_or_404
from django.db import transaction

from .models import (
    Service,
    CustomerRequest,
    CustomerAnswer,
)

from .forms import CustomerRequirementForm


def service_request(request, service_id):

    service = get_object_or_404(
        Service,
        id=service_id,
        active=True
    )

    if request.method == 'POST':

        form = CustomerRequirementForm(
            request.POST,
            request.FILES,
            service=service
        )

        if form.is_valid():

            with transaction.atomic():

                customer_request = CustomerRequest.objects.create(
                    customer_name=form.cleaned_data['customer_name'],
                    phone=form.cleaned_data['phone'],
                    email=form.cleaned_data['email'],
                    service=service,
                )
                for image_file in form.cleaned_data.get(
                    'reference_images', []
                ):

                    CustomerAttachment.objects.create(
                        customer_request=customer_request,
                        image=image_file
                    )

                for field_name, answer in form.cleaned_data.items():

                    if field_name.startswith('question_'):

                        question_id = field_name.replace(
                            'question_', ''
                        )

                        if answer != '' and answer is not None:

                            CustomerAnswer.objects.create(
                                customer_request=customer_request,
                                question_id=int(question_id),
                                answer=str(answer),
                            )

                            from boutique.services.notification_service import (
                                notify_new_customer_request,
                            )

                            transaction.on_commit(
                                lambda: notify_new_customer_request(customer_request)
                            )

            return render(
                request,
                'boutique/request_success.html',
                {
                    'customer_request': customer_request
                }
            )

    else:

        form = CustomerRequirementForm(
            service=service
        )

    return render(
        request,
        'boutique/service_request.html',
        {
            'service': service,
            'form': form,
        }
    )

CUSTOMER_VISIBLE_STATUSES = ("approved", "sent", "accepted", "rejected", "expired")


def _private_response(response):
    """Headers for pages whose URL contains a secret token.

    Referrer-Policy must NOT be "no-referrer": browsers then send
    "Origin: null" on form POSTs, which Django's CSRF check rejects.
    "same-origin" keeps the token URL from leaking to other sites while
    still sending a normal Origin on our own forms.
    """
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "same-origin"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def _get_visible_quotation(token):
    """Look up by secret token only. Drafts/pending quotes are never visible."""
    quotation = get_object_or_404(
        Quotation.objects.select_related(
            "customer_request__service"
        ).prefetch_related("items"),
        customer_access_token=token,
    )
    if quotation.status not in CUSTOMER_VISIBLE_STATUSES:
        raise Http404("Quotation not available")
    return quotation


def customer_quotation(request, token):
    quotation = _get_visible_quotation(token)
    context = {
        "quotation": quotation,
        "business": get_business_info(),
        "can_respond": (
            quotation.status in RESPONDABLE_STATUSES
            and not quotation.is_expired
        ),
        "is_expired": quotation.status == "expired" or (
            quotation.status in RESPONDABLE_STATUSES and quotation.is_expired
        ),
    }
    return _private_response(
        render(request, "boutique/customer_quotation.html", context)
    )


def customer_payment_summary(request, token):

    quotation = _get_visible_quotation(token)

    # An order is created when the customer accepts the quotation.
    order = (
        Order.objects
        .filter(quotation=quotation)
        .select_related(
            "customer_request",
            "customer_request__service",
        )
        .first()
    )

    context = {
        "quotation": quotation,
        "order": order,
        "business": get_business_info(),
    }

    if order is not None:

        transactions = order.payments.filter(
            status="completed"
        ).order_by(
            "payment_date",
            "created_at",
            "id",
        )

        total_paid = order.total_paid
        total_refunded = order.total_refunded
        net_paid = total_paid - total_refunded
        outstanding_balance = order.balance_due

        context.update({
            "transactions": transactions,
            "total_paid": total_paid,
            "total_refunded": total_refunded,
            "net_paid": net_paid,
            "outstanding_balance": outstanding_balance,
            "payment_status": order.payment_status,
        })

    response = render(
        request,
        "boutique/customer_payment_summary.html",
        context,
    )

    return _private_response(response)

def customer_payment_receipt_pdf(request, token, payment_id):

    quotation = _get_visible_quotation(token)

    # Find the order belonging to this exact quotation.
    order = Order.objects.filter(
        quotation=quotation
    ).first()

    if order is None:
        raise Http404("Order not available")

    # Customers can only download completed transactions
    # belonging to this quotation's order.
    payment = get_object_or_404(
        order.payments.filter(status="completed"),
        pk=payment_id,
    )

    pdf = generate_payment_receipt_pdf(payment)

    response = HttpResponse(
        pdf,
        content_type="application/pdf",
    )

    response["Content-Disposition"] = (
        f'attachment; filename="receipt-{payment.pk}.pdf"'
    )

    return _private_response(response)


def customer_quotation_pdf(request, token):
    quotation = _get_visible_quotation(token)
    pdf = generate_quotation_pdf(quotation)
    response = HttpResponse(pdf, content_type="application/pdf")
    disposition = "attachment" if request.GET.get("download") else "inline"
    response["Content-Disposition"] = (
        f'{disposition}; filename="quotation-{quotation.display_number}.pdf"'
    )
    return _private_response(response)


@require_POST
def customer_quotation_decision(request, token):
    quotation = _get_visible_quotation(token)

    try:
        record_customer_response(
            token,
            request.POST.get("decision"),
            request.POST.get("decision_notes", ""),
        )
    except QuotationError as exc:
        messages.error(request, str(exc))
        return redirect("customer_quotation", token=token)

    # Post/Redirect/Get: refreshing the confirmation page cannot re-submit.
    return redirect("customer_quotation_confirmation", token=token)


def customer_quotation_confirmation(request, token):
    quotation = _get_visible_quotation(token)
    if quotation.status not in ("accepted", "rejected"):
        return redirect("customer_quotation", token=token)
    return _private_response(
        render(
            request,
            "boutique/quotation_response_success.html",
            {
                "quotation": quotation,
                "decision": quotation.status,
                "business": get_business_info(),
            },
        )
    )

@login_required(login_url="/admin/login/")
def owner_dashboard(request):

    # Only authenticated staff members can access the dashboard.
    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to access this dashboard."
        )

    # Customer request summary
    total_requests = CustomerRequest.objects.count()

    pending_review = CustomerRequest.objects.filter(
        status__in=["submitted", "review"]
    ).count()

    active_orders = CustomerRequest.objects.filter(
        status="progress"
    ).count()

    completed_orders = CustomerRequest.objects.filter(
        status="completed"
    ).count()

    # Quotation summary
    total_quotations = Quotation.objects.count()

    pending_approval = Quotation.objects.filter(
        status="pending_approval"
    ).count()

    approved_quotations = Quotation.objects.filter(
        status="approved"
    ).count()

    sent_quotations = Quotation.objects.filter(
        status="sent"
    ).count()

    accepted_quotations = Quotation.objects.filter(
        status="accepted"
    ).count()

    rejected_quotations = Quotation.objects.filter(
        status="rejected"
    ).count()

    # Recent activity
    recent_requests = CustomerRequest.objects.select_related(
        "service"
    ).order_by("-created_at")[:10]

    recent_quotations = Quotation.objects.select_related(
        "customer_request"
    ).order_by("-created_at")[:10]

    total_production_tasks = ProductionTask.objects.count()

    pending_tasks = ProductionTask.objects.filter(
        status="pending"
    ).count()

    in_progress_tasks = ProductionTask.objects.filter(
        status="in_progress"
    ).count()

    completed_tasks = ProductionTask.objects.filter(
        status="completed"
    ).count()

    blocked_tasks = ProductionTask.objects.filter(
        status="blocked"
    ).count()

    recent_tasks = ProductionTask.objects.select_related(
        "customer_request"
    ).order_by("-created_at")[:10]

    context = {
        "total_requests": total_requests,
        "pending_review": pending_review,
        "active_orders": active_orders,
        "completed_orders": completed_orders,
        "total_quotations": total_quotations,
        "pending_approval": pending_approval,
        "approved_quotations": approved_quotations,
        "sent_quotations": sent_quotations,
        "accepted_quotations": accepted_quotations,
        "rejected_quotations": rejected_quotations,
        "recent_requests": recent_requests,
        "recent_quotations": recent_quotations,
        "total_production_tasks": total_production_tasks,
        "pending_tasks": pending_tasks,
        "in_progress_tasks": in_progress_tasks,
        "completed_tasks": completed_tasks,
        "blocked_tasks": blocked_tasks,
        "recent_tasks": recent_tasks,
    }

    return render(
        request,
        "boutique/owner_dashboard.html",
        context
    )

@login_required(login_url="/admin/login/")
def daily_collection_report(request):

    # Staff-only access
    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to access this report."
        )

    # Get selected date; default to today's local date.
    date_error = False
    date_value = request.GET.get("date", "").strip()

    if date_value:
        selected_date = parse_date(date_value)

        if selected_date is None:
            selected_date = timezone.localdate()
            date_error = True
    else:
        selected_date = timezone.localdate()

    # Build timezone-aware start and end boundaries.
    start_datetime = timezone.make_aware(
        datetime.combine(selected_date, time.min),
        timezone.get_current_timezone(),
    )

    end_datetime = timezone.make_aware(
        datetime.combine(
            selected_date + timedelta(days=1),
            time.min,
        ),
        timezone.get_current_timezone(),
    )

    # All transactions for the selected local date.
    daily_transactions = Payment.objects.filter(
        payment_date__gte=start_datetime,
        payment_date__lt=end_datetime,
    ).select_related(
        "order",
        "order__customer_request",
    ).order_by("-payment_date")

    # Completed collections.
    completed_payments = daily_transactions.filter(
        transaction_type="payment",
        status="completed",
    )
    
    # Completed payment totals grouped by payment method.
    payment_method_totals = (
        completed_payments
        .values("payment_method")
        .annotate(
            total=Sum("amount"),
            transaction_count=Count("id"),
        )
        .order_by("payment_method")
    )

    # Convert internal method codes into readable labels.
    payment_method_labels = dict(Payment.PAYMENT_METHODS)

    payment_method_report = []

    for item in payment_method_totals:
        payment_method_report.append({
            "method": payment_method_labels.get(
                item["payment_method"],
                item["payment_method"],
            ),
            "total": item["total"],
            "transaction_count": item["transaction_count"],
        })

    total_collections = (
        completed_payments.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    # Completed refunds.
    completed_refunds = daily_transactions.filter(
        transaction_type="refund",
        status="completed",
    )

    total_refunds = (
        completed_refunds.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    # Net collections.
    net_collections = total_collections - total_refunds

    # Pending and failed transactions.
    pending_transactions = daily_transactions.filter(
        status="pending"
    )

    failed_transactions = daily_transactions.filter(
        status="failed"
    )

    context = {
        "selected_date": selected_date,
        "date_error": date_error,
        "total_collections": total_collections,
        "total_refunds": total_refunds,
        "net_collections": net_collections,
        "pending_count": pending_transactions.count(),
        "pending_amount": (
            pending_transactions.aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0.00")
        ),
        "failed_count": failed_transactions.count(),
        "failed_amount": (
            failed_transactions.aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0.00")
        ),
        "completed_payment_count": completed_payments.count(),
        "completed_refund_count": completed_refunds.count(),
        "transactions": daily_transactions,
        "payment_method_report": payment_method_report,
    }

    return render(
        request,
        "boutique/daily_collection_report.html",
        context,
    )


@login_required(login_url="/admin/login/")
def daily_collection_report_csv(request):

    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to download this report."
        )

    date_value = request.GET.get("date", "").strip()

    selected_date = parse_date(date_value) if date_value else timezone.localdate()

    if selected_date is None:
        selected_date = timezone.localdate()

    start_datetime = timezone.make_aware(
        datetime.combine(selected_date, time.min),
        timezone.get_current_timezone(),
    )

    end_datetime = timezone.make_aware(
        datetime.combine(
            selected_date + timedelta(days=1),
            time.min,
        ),
        timezone.get_current_timezone(),
    )

    transactions = Payment.objects.filter(
        payment_date__gte=start_datetime,
        payment_date__lt=end_datetime,
    ).select_related(
        "order",
        "order__customer_request",
    ).order_by("payment_date", "created_at")

    response = HttpResponse(
        content_type="text/csv; charset=utf-8"
    )

    response["Content-Disposition"] = (
        f'attachment; filename="daily-collections-{selected_date}.csv"'
    )

    response.write("\ufeff")

    writer = csv.writer(response)

    writer.writerow([
        "Date",
        "Order Number",
        "Customer",
        "Transaction Type",
        "Payment Method",
        "Status",
        "Amount",
        "Reference",
    ])

    for transaction in transactions:
        writer.writerow([
            transaction.payment_date.strftime("%Y-%m-%d %H:%M:%S"),
            transaction.order.order_number,
            transaction.order.customer_request.customer_name,
            transaction.get_transaction_type_display(),
            transaction.get_payment_method_display(),
            transaction.get_status_display(),
            transaction.amount,
            transaction.transaction_reference,
        ])

    return response


@login_required(login_url="/admin/login/")
def monthly_collection_report(request):

    # Staff-only access
    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to access this report."
        )

    # Get selected month; default to current local month.
    month_error = False
    month_value = request.GET.get("month", "").strip()

    today = timezone.localdate()

    if month_value:
        try:
            selected_year, selected_month = map(
                int, month_value.split("-")
            )

            if not (1 <= selected_month <= 12):
                raise ValueError

            if not (1 <= selected_year <= 9999):
                raise ValueError

        except (ValueError, TypeError):
            selected_year = today.year
            selected_month = today.month
            month_error = True

    else:
        selected_year = today.year
        selected_month = today.month

    # First day of selected month.
    month_start = date(selected_year, selected_month, 1)

    # First day of next month.
    if selected_month == 12:
        next_month_start = date(selected_year + 1, 1, 1)
    else:
        next_month_start = date(
            selected_year,
            selected_month + 1,
            1,
        )

    # Timezone-aware monthly boundaries.
    start_datetime = timezone.make_aware(
        datetime.combine(month_start, time.min),
        timezone.get_current_timezone(),
    )

    end_datetime = timezone.make_aware(
        datetime.combine(next_month_start, time.min),
        timezone.get_current_timezone(),
    )

    # All transactions in selected month.
    monthly_transactions = Payment.objects.filter(
        payment_date__gte=start_datetime,
        payment_date__lt=end_datetime,
    ).select_related(
        "order",
        "order__customer_request",
    ).order_by("-payment_date")

    # Completed collections.
    completed_payments = monthly_transactions.filter(
        transaction_type="payment",
        status="completed",
    )

    total_collections = (
        completed_payments.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    # Completed refunds.
    completed_refunds = monthly_transactions.filter(
        transaction_type="refund",
        status="completed",
    )

    total_refunds = (
        completed_refunds.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    net_collections = total_collections - total_refunds

    # Pending and failed transactions.
    pending_transactions = monthly_transactions.filter(
        status="pending"
    )

    failed_transactions = monthly_transactions.filter(
        status="failed"
    )

    # Payment method-wise completed collections.
    payment_method_totals = (
        completed_payments
        .values("payment_method")
        .annotate(
            total=Sum("amount"),
            transaction_count=Count("id"),
        )
        .order_by("payment_method")
    )

    payment_method_labels = dict(Payment.PAYMENT_METHODS)

    payment_method_report = [
        {
            "method": payment_method_labels.get(
                item["payment_method"],
                item["payment_method"],
            ),
            "total": item["total"],
            "transaction_count": item["transaction_count"],
        }
        for item in payment_method_totals
    ]

    context = {
        "selected_month": month_start,
        "month_value": month_start.strftime("%Y-%m"),
        "month_error": month_error,

        "total_collections": total_collections,
        "total_refunds": total_refunds,
        "net_collections": net_collections,

        "completed_payment_count": completed_payments.count(),
        "completed_refund_count": completed_refunds.count(),

        "pending_count": pending_transactions.count(),
        "pending_amount": (
            pending_transactions.aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0.00")
        ),

        "failed_count": failed_transactions.count(),
        "failed_amount": (
            failed_transactions.aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0.00")
        ),

        "payment_method_report": payment_method_report,
        "transactions": monthly_transactions,
    }

    return render(
        request,
        "boutique/monthly_collection_report.html",
        context,
    )


@login_required(login_url="/admin/login/")
def monthly_collection_report_csv(request):

    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to download this report."
        )

    month_value = request.GET.get("month", "").strip()

    selected_month = None

    if month_value:
        try:
            selected_month = datetime.strptime(
                month_value,
                "%Y-%m",
            ).date().replace(day=1)
        except ValueError:
            selected_month = None

    if selected_month is None:
        today = timezone.localdate()
        selected_month = today.replace(day=1)

    start_date = selected_month

    if start_date.month == 12:
        end_date = start_date.replace(
            year=start_date.year + 1,
            month=1,
        )
    else:
        end_date = start_date.replace(
            month=start_date.month + 1,
        )

    start_datetime = timezone.make_aware(
        datetime.combine(start_date, time.min),
        timezone.get_current_timezone(),
    )

    end_datetime = timezone.make_aware(
        datetime.combine(end_date, time.min),
        timezone.get_current_timezone(),
    )

    transactions = Payment.objects.filter(
        payment_date__gte=start_datetime,
        payment_date__lt=end_datetime,
    ).select_related(
        "order",
        "order__customer_request",
    ).order_by("payment_date", "created_at")

    response = HttpResponse(
        content_type="text/csv; charset=utf-8"
    )

    response["Content-Disposition"] = (
        f'attachment; filename="monthly-collections-{start_date:%Y-%m}.csv"'
    )

    response.write("\ufeff")

    writer = csv.writer(response)

    writer.writerow([
        "Date",
        "Order Number",
        "Customer",
        "Transaction Type",
        "Payment Method",
        "Status",
        "Amount",
        "Reference",
    ])

    for transaction in transactions:
        writer.writerow([
            transaction.payment_date.strftime("%Y-%m-%d %H:%M:%S"),
            transaction.order.order_number,
            transaction.order.customer_request.customer_name,
            transaction.get_transaction_type_display(),
            transaction.get_payment_method_display(),
            transaction.get_status_display(),
            transaction.amount,
            transaction.transaction_reference,
        ])

    return response


@login_required(login_url="/admin/login/")
def date_range_collection_report(request):

    # Staff-only access
    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to access this report."
        )

    today = timezone.localdate()

    # Read selected dates.
    start_value = request.GET.get("start_date", "").strip()
    end_value = request.GET.get("end_date", "").strip()

    date_error = False
    date_range_error = False

    # Default to current month when no dates are supplied.
    if not start_value and not end_value:
        start_date = today.replace(day=1)
        end_date = today

    else:
        start_date = parse_date(start_value) if start_value else None
        end_date = parse_date(end_value) if end_value else None

        if start_date is None or end_date is None:
            date_error = True
            start_date = today.replace(day=1)
            end_date = today

    # Validate date range.
    if end_date < start_date:
        date_range_error = True
        start_date = today.replace(day=1)
        end_date = today

    # Inclusive end date:
    # Use midnight of the day after the selected end date.
    start_datetime = timezone.make_aware(
        datetime.combine(start_date, time.min),
        timezone.get_current_timezone(),
    )

    end_datetime = timezone.make_aware(
        datetime.combine(
            end_date + timedelta(days=1),
            time.min,
        ),
        timezone.get_current_timezone(),
    )

    # Transactions within selected date range.
    range_transactions = Payment.objects.filter(
        payment_date__gte=start_datetime,
        payment_date__lt=end_datetime,
    ).select_related(
        "order",
        "order__customer_request",
    ).order_by("-payment_date")

    # Completed collections.
    completed_payments = range_transactions.filter(
        transaction_type="payment",
        status="completed",
    )

    total_collections = (
        completed_payments.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    # Completed refunds.
    completed_refunds = range_transactions.filter(
        transaction_type="refund",
        status="completed",
    )

    total_refunds = (
        completed_refunds.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    # Net collections.
    net_collections = total_collections - total_refunds

    # Pending and failed transactions.
    pending_transactions = range_transactions.filter(
        status="pending"
    )

    failed_transactions = range_transactions.filter(
        status="failed"
    )

    # Payment method-wise completed collections.
    payment_method_totals = (
        completed_payments
        .values("payment_method")
        .annotate(
            total=Sum("amount"),
            transaction_count=Count("id"),
        )
        .order_by("payment_method")
    )

    payment_method_labels = dict(Payment.PAYMENT_METHODS)

    payment_method_report = [
        {
            "method": payment_method_labels.get(
                item["payment_method"],
                item["payment_method"],
            ),
            "total": item["total"],
            "transaction_count": item["transaction_count"],
        }
        for item in payment_method_totals
    ]

    context = {
        "start_date": start_date,
        "end_date": end_date,
        "start_date_value": start_date.isoformat(),
        "end_date_value": end_date.isoformat(),

        "date_error": date_error,
        "date_range_error": date_range_error,

        "total_collections": total_collections,
        "total_refunds": total_refunds,
        "net_collections": net_collections,

        "completed_payment_count": completed_payments.count(),
        "completed_refund_count": completed_refunds.count(),

        "pending_count": pending_transactions.count(),
        "pending_amount": (
            pending_transactions.aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0.00")
        ),

        "failed_count": failed_transactions.count(),
        "failed_amount": (
            failed_transactions.aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0.00")
        ),

        "payment_method_report": payment_method_report,
        "transactions": range_transactions,
    }

    return render(
        request,
        "boutique/date_range_collection_report.html",
        context,
    )


@login_required(login_url="/admin/login/")
def date_range_collection_report_csv(request):

    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to download this report."
        )

    today = timezone.localdate()

    start_value = request.GET.get("start_date", "").strip()
    end_value = request.GET.get("end_date", "").strip()

    if not start_value and not end_value:
        start_date = today.replace(day=1)
        end_date = today
    else:
        start_date = parse_date(start_value) if start_value else None
        end_date = parse_date(end_value) if end_value else None

        if start_date is None or end_date is None or end_date < start_date:
            start_date = today.replace(day=1)
            end_date = today

    start_datetime = timezone.make_aware(
        datetime.combine(start_date, time.min),
        timezone.get_current_timezone(),
    )

    end_datetime = timezone.make_aware(
        datetime.combine(
            end_date + timedelta(days=1),
            time.min,
        ),
        timezone.get_current_timezone(),
    )

    transactions = Payment.objects.filter(
        payment_date__gte=start_datetime,
        payment_date__lt=end_datetime,
    ).select_related(
        "order",
        "order__customer_request",
    ).order_by("payment_date", "created_at")

    response = HttpResponse(
        content_type="text/csv; charset=utf-8"
    )

    response["Content-Disposition"] = (
        f'attachment; filename="collection-report-{start_date}-to-{end_date}.csv"'
    )

    response.write("\ufeff")

    writer = csv.writer(response)

    writer.writerow([
        "Date",
        "Order Number",
        "Customer",
        "Transaction Type",
        "Payment Method",
        "Status",
        "Amount",
        "Reference",
    ])

    for transaction in transactions:
        writer.writerow([
            transaction.payment_date.strftime("%Y-%m-%d %H:%M:%S"),
            transaction.order.order_number,
            transaction.order.customer_request.customer_name,
            transaction.get_transaction_type_display(),
            transaction.get_payment_method_display(),
            transaction.get_status_display(),
            transaction.amount,
            transaction.transaction_reference,
        ])

    return response


@login_required(login_url="/admin/login/")
def outstanding_balance_report(request):

    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to access this report."
        )

    money_field = DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    zero = Value(
        Decimal("0.00"),
        output_field=money_field,
    )

    outstanding_orders = (
        Order.objects
        .exclude(status="cancelled")
        .select_related(
            "customer_request",
            "customer_request__service",
        )
        .annotate(
            report_total_paid=Coalesce(
                Sum(
                    "payments__amount",
                    filter=Q(
                        payments__transaction_type="payment",
                        payments__status="completed",
                    ),
                ),
                zero,
                output_field=money_field,
            ),
            report_total_refunded=Coalesce(
                Sum(
                    "payments__amount",
                    filter=Q(
                        payments__transaction_type="refund",
                        payments__status="completed",
                    ),
                ),
                zero,
                output_field=money_field,
            ),
        )
        .annotate(
            report_net_paid=ExpressionWrapper(
                F("report_total_paid")
                - F("report_total_refunded"),
                output_field=money_field,
            )
        )
        .annotate(
            report_balance_due=Greatest(
                zero,
                ExpressionWrapper(
                    F("agreed_amount") - F("report_net_paid"),
                    output_field=money_field,
                ),
            ),
            report_payment_status=Case(
                When(
                    report_net_paid__lte=zero,
                    then=Value("Unpaid"),
                ),
                When(
                    report_net_paid__lt=F("agreed_amount"),
                    then=Value("Partially Paid"),
                ),
                default=Value("Paid"),
                output_field=CharField(),
            ),
        )
        .filter(report_balance_due__gt=zero)
        .order_by("-report_balance_due", "-created_at")
    )

    summary = outstanding_orders.aggregate(
        outstanding_order_count=Count("id"),
        total_order_value=Coalesce(
            Sum("agreed_amount"),
            zero,
            output_field=money_field,
        ),
        total_net_paid=Coalesce(
            Sum("report_net_paid"),
            zero,
            output_field=money_field,
        ),
        total_outstanding=Coalesce(
            Sum("report_balance_due"),
            zero,
            output_field=money_field,
        ),
    )

    context = {
        "outstanding_orders": outstanding_orders,
        **summary,
    }

    return render(
        request,
        "boutique/outstanding_balance_report.html",
        context,
    )

@login_required(login_url="/admin/login/")
def order_payment_ledger(request, order_id):

    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to access this ledger."
        )

    order = get_object_or_404(
        Order.objects.select_related(
            "customer_request",
            "customer_request__service",
            "quotation",
        ),
        pk=order_id,
    )

    transactions = order.payments.order_by(
        "payment_date",
        "created_at",
        "id",
    )

    total_paid = Decimal("0.00")
    total_refunded = Decimal("0.00")

    running_balance = order.agreed_amount

    transaction_history = []

    for payment in transactions:

        if payment.status == "completed":

            if payment.transaction_type == "payment":
                total_paid += payment.amount
                running_balance -= payment.amount

            elif payment.transaction_type == "refund":
                total_refunded += payment.amount
                running_balance += payment.amount

        # Protect against a negative displayed balance.
        running_balance = max(
            Decimal("0.00"),
            running_balance,
        )

        transaction_history.append({
            "payment": payment,
            "running_balance": running_balance,
        })

    net_paid = total_paid - total_refunded

    outstanding_balance = max(
        Decimal("0.00"),
        order.agreed_amount - net_paid,
    )

    if net_paid <= Decimal("0.00"):
        payment_status = "Unpaid"

    elif net_paid < order.agreed_amount:
        payment_status = "Partially Paid"

    else:
        payment_status = "Paid"

    context = {
        "order": order,
        "transaction_history": transaction_history,
        "total_paid": total_paid,
        "total_refunded": total_refunded,
        "net_paid": net_paid,
        "outstanding_balance": outstanding_balance,
        "payment_status": payment_status,
    }

    response = render(
        request,
        "boutique/order_payment_ledger.html",
        context,
    )

    response["Cache-Control"] = "private, no-store"

    return response


@login_required(login_url="/admin/login/")
def payment_method_collection_report(request):

    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to access this report."
        )

    today = timezone.localdate()

    start_value = request.GET.get("start_date", "").strip()
    end_value = request.GET.get("end_date", "").strip()

    date_error = False
    date_range_error = False

    if not start_value and not end_value:
        start_date = today.replace(day=1)
        end_date = today
    else:
        start_date = parse_date(start_value) if start_value else None
        end_date = parse_date(end_value) if end_value else None

        if start_date is None or end_date is None:
            date_error = True
            start_date = today.replace(day=1)
            end_date = today

    if end_date < start_date:
        date_range_error = True
        start_date = today.replace(day=1)
        end_date = today

    start_datetime = timezone.make_aware(
        datetime.combine(start_date, time.min),
        timezone.get_current_timezone(),
    )

    end_datetime = timezone.make_aware(
        datetime.combine(end_date + timedelta(days=1), time.min),
        timezone.get_current_timezone(),
    )

    transactions = Payment.objects.filter(
        payment_date__gte=start_datetime,
        payment_date__lt=end_datetime,
    ).select_related(
        "order",
        "order__customer_request",
    )

    completed_payments = transactions.filter(
        transaction_type="payment",
        status="completed",
    )

    completed_refunds = transactions.filter(
        transaction_type="refund",
        status="completed",
    )

    payment_method_totals = (
        completed_payments.values("payment_method")
        .annotate(
            total=Sum("amount"),
            transaction_count=Count("id"),
        )
        .order_by("payment_method")
    )

    totals_by_method = {
        item["payment_method"]: item
        for item in payment_method_totals
    }

    payment_method_report = []

    for method_value, method_label in Payment.PAYMENT_METHODS:
        item = totals_by_method.get(method_value, {})

        payment_method_report.append({
            "method": method_value,
            "label": method_label,
            "total": item.get("total") or Decimal("0.00"),
            "transaction_count": item.get("transaction_count", 0),
        })

    total_collections = (
        completed_payments.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    total_refunds = (
        completed_refunds.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    net_collections = total_collections - total_refunds

    context = {
        "start_date": start_date,
        "end_date": end_date,
        "start_date_value": start_date.isoformat(),
        "end_date_value": end_date.isoformat(),
        "date_error": date_error,
        "date_range_error": date_range_error,
        "payment_method_report": payment_method_report,
        "total_collections": total_collections,
        "total_refunds": total_refunds,
        "net_collections": net_collections,
        "completed_payment_count": completed_payments.count(),
        "completed_refund_count": completed_refunds.count(),
        "transactions": transactions.order_by(
            "-payment_date", "-created_at"
        ),
    }

    return render(
        request,
        "boutique/payment_method_collection_report.html",
        context,
    )


@login_required(login_url="/admin/login/")
def payment_method_collection_report_csv(request):

    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to download this report."
        )

    today = timezone.localdate()

    start_value = request.GET.get("start_date", "").strip()
    end_value = request.GET.get("end_date", "").strip()

    if not start_value and not end_value:
        start_date = today.replace(day=1)
        end_date = today
    else:
        start_date = parse_date(start_value) if start_value else None
        end_date = parse_date(end_value) if end_value else None

        if (
            start_date is None
            or end_date is None
            or end_date < start_date
        ):
            start_date = today.replace(day=1)
            end_date = today

    start_datetime = timezone.make_aware(
        datetime.combine(start_date, time.min),
        timezone.get_current_timezone(),
    )

    end_datetime = timezone.make_aware(
        datetime.combine(
            end_date + timedelta(days=1),
            time.min,
        ),
        timezone.get_current_timezone(),
    )

    transactions = Payment.objects.filter(
        payment_date__gte=start_datetime,
        payment_date__lt=end_datetime,
    ).select_related(
        "order",
        "order__customer_request",
    ).order_by("payment_date", "created_at")

    completed_payments = transactions.filter(
        transaction_type="payment",
        status="completed",
    )

    completed_refunds = transactions.filter(
        transaction_type="refund",
        status="completed",
    )

    method_totals = {
        item["payment_method"]: item
        for item in completed_payments.values(
            "payment_method"
        ).annotate(
            total=Sum("amount"),
            transaction_count=Count("id"),
        )
    }

    total_refunds = (
        completed_refunds.aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
    )

    response = HttpResponse(
        content_type="text/csv; charset=utf-8"
    )

    response["Content-Disposition"] = (
        f'attachment; filename="payment-method-report-'
        f'{start_date}-to-{end_date}.csv"'
    )

    response.write("\ufeff")

    writer = csv.writer(response)

    # Payment-method summary
    writer.writerow(["PAYMENT METHOD SUMMARY"])
    writer.writerow([
        "Payment Method",
        "Completed Collections",
        "Transaction Count",
    ])

    total_collections = Decimal("0.00")

    for method_value, method_label in Payment.PAYMENT_METHODS:
        item = method_totals.get(method_value, {})

        amount = item.get("total") or Decimal("0.00")
        count = item.get("transaction_count", 0)

        total_collections += amount

        writer.writerow([
            method_label,
            amount,
            count,
        ])

    writer.writerow([
        "TOTAL COLLECTIONS",
        total_collections,
        completed_payments.count(),
    ])

    writer.writerow([])
    writer.writerow(["REFUND SUMMARY"])
    writer.writerow(["Completed Refunds", total_refunds])

    writer.writerow([
        "NET COLLECTIONS",
        total_collections - total_refunds,
    ])

    # Transaction details
    writer.writerow([])
    writer.writerow(["TRANSACTION DETAILS"])

    writer.writerow([
        "Date",
        "Order Number",
        "Customer",
        "Transaction Type",
        "Payment Method",
        "Status",
        "Amount",
        "Reference",
    ])

    for transaction in transactions:
        writer.writerow([
            transaction.payment_date.strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            transaction.order.order_number,
            transaction.order.customer_request.customer_name,
            transaction.get_transaction_type_display(),
            transaction.get_payment_method_display(),
            transaction.get_status_display(),
            transaction.amount,
            transaction.transaction_reference,
        ])

    return response

@login_required(login_url="/admin/login/")
def financial_reconciliation_report(request):

    if not request.user.is_staff:
        return HttpResponseForbidden(
            "You do not have permission to access this report."
        )

    orders = (
        Order.objects
        .exclude(status="cancelled")
        .prefetch_related("payments")
        .order_by("order_number")
    )

    zero = Decimal("0.00")

    order_count = 0
    total_order_value = zero
    total_collections = zero
    total_refunds = zero
    total_outstanding = zero

    completed_payment_count = 0
    completed_refund_count = 0
    pending_count = 0
    pending_amount = zero
    failed_count = 0
    failed_amount = zero

    for order in orders:
        order_count += 1
        total_order_value += order.agreed_amount

        order_paid = zero
        order_refunded = zero

        for transaction in order.payments.all():

            if transaction.status == "completed":
                if transaction.transaction_type == "payment":
                    order_paid += transaction.amount
                    total_collections += transaction.amount
                    completed_payment_count += 1

                elif transaction.transaction_type == "refund":
                    order_refunded += transaction.amount
                    total_refunds += transaction.amount
                    completed_refund_count += 1

            elif transaction.status == "pending":
                pending_count += 1
                pending_amount += transaction.amount

            elif transaction.status == "failed":
                failed_count += 1
                failed_amount += transaction.amount

        net_paid = order_paid - order_refunded

        order_balance = max(
            zero,
            order.agreed_amount - net_paid,
        )

        total_outstanding += order_balance

    net_collections = total_collections - total_refunds

    reconciliation_difference = (
        total_order_value
        - net_collections
        - total_outstanding
    )

    context = {
        "order_count": order_count,
        "total_order_value": total_order_value,
        "total_collections": total_collections,
        "total_refunds": total_refunds,
        "net_collections": net_collections,
        "total_outstanding": total_outstanding,
        "reconciliation_difference": reconciliation_difference,
        "completed_payment_count": completed_payment_count,
        "completed_refund_count": completed_refund_count,
        "pending_count": pending_count,
        "pending_amount": pending_amount,
        "failed_count": failed_count,
        "failed_amount": failed_amount,
    }

    response = render(
        request,
        "boutique/financial_reconciliation_report.html",
        context,
    )

    response["Cache-Control"] = "private, no-store"

    return response
