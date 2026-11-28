import secrets

from django.db import migrations, models

import boutique.models


def fill_tokens(apps, schema_editor):
    """Give every existing quotation its OWN random token.

    A plain AddField with a unique callable default would reuse one value
    for all existing rows and fail on the unique constraint.
    """
    Quotation = apps.get_model("boutique", "Quotation")
    for quotation in Quotation.objects.filter(customer_access_token__isnull=True):
        quotation.customer_access_token = secrets.token_urlsafe(32)
        quotation.save(update_fields=["customer_access_token"])


class Migration(migrations.Migration):

    dependencies = [
        ("boutique", "0004_quotation_quotationitem"),
    ]

    operations = [
        # 1. Add the token as nullable, non-unique so existing rows are valid.
        migrations.AddField(
            model_name="quotation",
            name="customer_access_token",
            field=models.CharField(max_length=64, null=True, editable=False),
        ),
        # 2. Fill in a distinct token for each existing quotation.
        migrations.RunPython(fill_tokens, migrations.RunPython.noop),
        # 3. Make it required + unique, matching the model definition.
        migrations.AlterField(
            model_name="quotation",
            name="customer_access_token",
            field=models.CharField(
                default=boutique.models.generate_quotation_token,
                editable=False,
                max_length=64,
                unique=True,
            ),
        ),
        migrations.AddField(
            model_name="quotation",
            name="customer_decision_notes",
            field=models.TextField(blank=True, default=""),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="quotation",
            name="last_delivery_error",
            field=models.TextField(blank=True, default="", editable=False),
            preserve_default=False,
        ),
    ]
