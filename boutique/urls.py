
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
        "quotation/<str:token>/payments/<int:payment_id>/receipt/",
        views.customer_payment_receipt_pdf,
        name="customer_payment_receipt_pdf",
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

    path(
        "owner/reports/outstanding-balances/",
        views.outstanding_balance_report,
        name="outstanding_balance_report",
    ),

    path(
        "owner/reports/monthly-collections/",
        views.monthly_collection_report,
        name="monthly_collection_report",
    ),

    path(
        "owner/reports/monthly-collections/export/",
        views.monthly_collection_report_csv,
        name="monthly_collection_report_csv",
    ),

    path(
        "owner/reports/date-range-collections/",
        views.date_range_collection_report,
        name="date_range_collection_report",
    ),

    path(
        "owner/reports/date-range-collections/export/",
        views.date_range_collection_report_csv,
        name="date_range_collection_report_csv",
    ),

    path(
        "owner/reports/payment-method-collections/export/",
        views.payment_method_collection_report_csv,
        name="payment_method_collection_report_csv",
    ),

    path(
        "owner/reports/financial-reconciliation/",
        views.financial_reconciliation_report,
        name="financial_reconciliation_report",
    ),

    path(
        "owner/reports/payment-method-collections/",
        views.payment_method_collection_report,
        name="payment_method_collection_report",
    ),

    path(
        "owner/reports/daily-collections/export/",
        views.daily_collection_report_csv,
        name="daily_collection_report_csv",
    ),

    path(
        "owner/orders/<int:order_id>/ledger/",
        views.order_payment_ledger,
        name="order_payment_ledger",
    ),

    path(
        "quotation/<str:token>/payments/",
        views.customer_payment_summary,
        name="customer_payment_summary",
    ),

]
