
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

from django.db.models import Sum, Count, Q
from django.utils.dateparse import parse_date

from .models import Payment, Order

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