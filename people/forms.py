import uuid
from io import BytesIO

from django import forms
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, ImageOps

from .models import Person, intl_digits

MAX_PHOTO_BYTES = 5 * 1024 * 1024
PLACEHOLDERS = {
    "first_name": "e.g. Grace",
    "last_name": "e.g. Mensah",
    "phone": "e.g. 677 123 456",
    "whatsapp": "Leave empty if same as phone",
    "email": "name@example.com",
    "address": "Neighbourhood or street",
    "occupation": "e.g. Student, Teacher",
    "invited_by": "Who invited them?",
}


def _tidy(name):
    name = name.strip()
    return name.title() if name.islower() or name.isupper() else name


class PersonForm(forms.ModelForm):
    class Meta:
        model = Person
        fields = [
            "first_name", "last_name", "gender", "date_of_birth", "marital_status",
            "occupation", "phone", "whatsapp", "email", "address", "photo",
            "status", "joined_on", "source", "invited_by", "notes",
        ]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "joined_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "phone": forms.TextInput(attrs={"type": "tel", "inputmode": "tel"}),
            "whatsapp": forms.TextInput(attrs={"type": "tel", "inputmode": "tel"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "photo": forms.FileInput(attrs={"accept": "image/*", "data-photo-input": ""}),
        }

    def __init__(self, *args, church=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.church = church
        for name, text in PLACEHOLDERS.items():
            if name in self.fields:
                self.fields[name].widget.attrs["placeholder"] = text
        for name, choices in (
            ("gender", Person.Gender.choices),
            ("marital_status", Person.Marital.choices),
            ("source", Person.Source.choices),
        ):
            if name in self.fields:
                self.fields[name].choices = [("", "Select...")] + list(choices)
        self.fields["first_name"].widget.attrs["autofocus"] = True
        if "phone" in self.fields:
            self.fields["phone"].help_text = "No country code needed for Cameroon numbers."
        if "notes" in self.fields:
            self.fields["notes"].help_text = "Visible to church staff only."

    def clean_first_name(self):
        return _tidy(self.cleaned_data["first_name"])

    def clean_last_name(self):
        return _tidy(self.cleaned_data["last_name"])

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if not isinstance(photo, UploadedFile):
            return photo  # nothing new uploaded
        if photo.size > MAX_PHOTO_BYTES:
            raise forms.ValidationError("The photo must be smaller than 5 MB.")
        try:
            image = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
        except Exception:
            raise forms.ValidationError("Upload a valid image file.")
        image.thumbnail((800, 800))
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=85, optimize=True)
        return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.jpg")

    def clean(self):
        cleaned = super().clean()
        first, last, phone = cleaned.get("first_name"), cleaned.get("last_name"), cleaned.get("phone")
        if self.church and first and last and phone:
            same_name = Person.objects.filter(
                church=self.church, first_name__iexact=first, last_name__iexact=last,
            )
            if self.instance.pk:
                same_name = same_name.exclude(pk=self.instance.pk)
            if any(intl_digits(p.phone) == intl_digits(phone) for p in same_name):
                raise forms.ValidationError(
                    f"{first} {last} is already registered with this phone number."
                )
        return cleaned


class QuickFirstTimerForm(PersonForm):
    class Meta(PersonForm.Meta):
        fields = ["first_name", "last_name", "phone", "gender", "source", "invited_by"]
