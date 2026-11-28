
from django.urls import path
from . import views

urlpatterns = [

    path(
        '',
        views.home,
        name='home'
    ),

    path(
        'service/<int:service_id>/request/',
        views.service_request,
        name='service_request'
    ),
    path(
        "quotation/<str:token>/",
        views.customer_quotation,
        name="customer_quotation",
    ),

    path(
        "quotation/<str:token>/pdf/",
        views.customer_quotation_pdf,
        name="customer_quotation_pdf",
    ),

    path(
        "quotation/<str:token>/decision/",
        views.customer_quotation_decision,
        name="customer_quotation_decision",
    ),
    path(
        "quotation/<str:token>/confirmation/",
        views.customer_quotation_confirmation,
        name="customer_quotation_confirmation",
    ),

    path(
        "owner/dashboard/",
        views.owner_dashboard,
        name="owner_dashboard",
    ),

    path(
        "owner/reports/daily-collections/",
        views.daily_collection_report,
        name="daily_collection_report",
    ),

]
