"""Single place that reads business details, so nothing is hardcoded in views."""
from django.conf import settings


def get_business_info():
    return {
        "name": settings.BUSINESS_NAME,
        "address": settings.BUSINESS_ADDRESS,
        "phone": settings.BUSINESS_PHONE,
        "email": settings.BUSINESS_EMAIL,
        "currency": settings.CURRENCY_SYMBOL,
        "terms": list(settings.QUOTATION_TERMS),
    }
