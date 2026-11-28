
from django.shortcuts import render
from .models import Service
from .models import CustomerAttachment
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from django.contrib import messages

from .models import Quotation
from .pdf_utils import generate_quotation_pdf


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

def customer_quotation(request, token):
    quotation = get_object_or_404(
        Quotation.objects.select_related(
            "customer_request"
        ).prefetch_related("items"),
        customer_access_token=token,
    )

    if quotation.status not in ["approved", "sent", "accepted", "rejected"]:
        return HttpResponse(
            "This quotation is not available for customer review.",
            status=403
        )

    return render(
        request,
        "boutique/customer_quotation.html",
        {"quotation": quotation}
    )


def customer_quotation_pdf(request, token):
    quotation = get_object_or_404(
        Quotation.objects.select_related(
            "customer_request"
        ).prefetch_related("items"),
        customer_access_token=token,
    )

    if quotation.status not in ["approved", "sent", "accepted", "rejected"]:
        return HttpResponse(
            "This quotation is not available.",
            status=403
        )

    pdf = generate_quotation_pdf(quotation)

    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'inline; filename="quotation-{quotation.pk}.pdf"'
    )

    return response


@require_http_methods(["POST"])
def customer_quotation_decision(request, token):
    quotation = get_object_or_404(
        Quotation,
        customer_access_token=token,
    )

    if quotation.status not in ["approved", "sent"]:
        messages.error(
            request,
            "This quotation has already been responded to or is unavailable."
        )
        return redirect(
            "customer_quotation",
            token=token
        )

    decision = request.POST.get("decision")

    if decision not in ["accepted", "rejected"]:
        messages.error(request, "Invalid response.")
        return redirect("customer_quotation", token=token)

    quotation.status = decision
    quotation.customer_decision_notes = request.POST.get(
        "decision_notes", ""
    ).strip()
    quotation.customer_responded_at = timezone.now()
    quotation.save(
        update_fields=[
            "status",
            "customer_decision_notes",
            "customer_responded_at",
        ]
    )

    return render(
        request,
        "boutique/quotation_response_success.html",
        {
            "quotation": quotation,
            "decision": decision,
        }
    )