
from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_image_file_extension
from .models import (
    Service,
    ServiceQuestion,
)


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    widget = MultipleFileInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_file_clean = super().clean

        if not data:
            return []

        if not isinstance(data, (list, tuple)):
            data = [data]

        cleaned_files = []

        for uploaded_file in data:
            if uploaded_file:
                cleaned_files.append(
                    single_file_clean(uploaded_file, initial)
                )

        return cleaned_files


class CustomerRequirementForm(forms.Form):

    customer_name = forms.CharField(
        max_length=150,
        label="Your Name"
    )

    phone = forms.CharField(
        max_length=20,
        label="Mobile Number"
    )

    email = forms.EmailField(
        required=False,
        label="Email Address"
    )

    reference_images = MultipleImageField(
    required=False,
    label="Upload Reference Images",
    help_text="Upload up to 5 images, maximum 5 MB each.",
    widget=MultipleFileInput(attrs={
        "accept": "image/jpeg,image/png,image/webp",
        "multiple": True,
    })
)

    def __init__(self, *args, service=None, **kwargs):

        super().__init__(*args, **kwargs)

        self.service = service

        if service is None:
            return

        questions = ServiceQuestion.objects.filter(
            service=service,
            active=True
        ).order_by('display_order', 'id')

        for question in questions:

            field_name = f"question_{question.id}"

            common_options = {
                'label': question.question,
                'required': question.required,
            }

            if question.question_type == 'text':

                field = forms.CharField(
                    **common_options
                )

            elif question.question_type == 'textarea':

                field = forms.CharField(
                    widget=forms.Textarea(attrs={
                        'rows': 4
                    }),
                    **common_options
                )

            elif question.question_type == 'select':

                choices = [
                    (option, option)
                    for option in question.options
                ]

                field = forms.ChoiceField(
                    choices=[
                        ('', 'Select an option')
                    ] + choices,
                    **common_options
                )

            elif question.question_type == 'number':

                field = forms.IntegerField(
                    min_value=0,
                    **common_options
                )

            else:
                continue

            self.fields[field_name] = field

def clean_reference_images(self):

    images = self.cleaned_data.get("reference_images", [])

    if len(images) > 5:
        raise forms.ValidationError(
            "You can upload a maximum of 5 images."
        )

    max_size = 5 * 1024 * 1024

    allowed_types = {
        "image/jpeg",
        "image/png",
        "image/webp",
    }

    for image in images:

        if image.size > max_size:
            raise forms.ValidationError(
                f"{image.name} exceeds the 5 MB limit."
            )

        if image.content_type not in allowed_types:
            raise forms.ValidationError(
                f"{image.name} is not an allowed image type."
            )

    return images

class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):

    widget = MultipleFileInput

    def clean(self, data, initial=None):

        single_file_clean = super().clean

        if isinstance(data, (list, tuple)):

            return [
                single_file_clean(item, initial)
                for item in data
            ]

        if data:
            return [single_file_clean(data, initial)]

        return []
