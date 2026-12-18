"""Import members from a CSV or Excel file."""
import csv
import datetime
import io

from django.contrib import messages
from django.db import transaction
from django.shortcuts import render

from people.models import Person

from .permissions import ChurchStaffRequiredMixin
from django.views import View

ALIASES = {
    "first_name": {"first name", "firstname", "first_name", "given name"},
    "last_name": {"last name", "lastname", "last_name", "surname", "family name"},
    "name": {"name", "full name", "fullname", "full_name"},
    "phone": {"phone", "phone number", "telephone", "tel", "mobile"},
    "whatsapp": {"whatsapp", "whatsapp number"},
    "email": {"email", "e-mail", "email address"},
    "address": {"address", "residence", "residential address"},
    "occupation": {"occupation", "profession", "job"},
    "date_of_birth": {"date of birth", "dob", "birthday", "birth date", "date_of_birth"},
    "status": {"status", "stage"},
    "joined_on": {"joined", "joined on", "date joined", "joined_on"},
}
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y")


def _key(header):
    h = str(header or "").strip().lower()
    for field, names in ALIASES.items():
        if h in names:
            return field
    return None


def _date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def read_rows(upload):
    """Yield dicts keyed by our field names."""
    name = upload.name.lower()
    if name.endswith(".xlsx"):
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise ValueError("Excel files need openpyxl (pip install openpyxl). Save the file as CSV instead.")
        sheet = load_workbook(upload, read_only=True, data_only=True).active
        table = list(sheet.iter_rows(values_only=True))
    elif name.endswith(".csv"):
        text = upload.read().decode("utf-8-sig", errors="replace")
        table = list(csv.reader(io.StringIO(text)))
    else:
        raise ValueError("Upload a .csv or .xlsx file.")
    if not table:
        raise ValueError("The file is empty.")
    keys = [_key(h) for h in table[0]]
    if not ({"name", "first_name"} & set(keys)):
        raise ValueError("No name column found. Use 'Name' or 'First name' and 'Last name' as headings.")
    for number, row in enumerate(table[1:], start=2):
        if not any(str(c or "").strip() for c in row):
            continue
        yield number, {k: row[i] for i, k in enumerate(keys) if k and i < len(row)}


class ImportPeopleView(ChurchStaffRequiredMixin, View):
    template = "core/import_people.html"

    def get(self, request):
        return render(request, self.template, {"fields": [
            "Name (or First name and Last name)", "Phone", "WhatsApp", "Email", "Address",
            "Occupation", "Date of birth", "Status (first_timer, new_convert, member, worker)", "Joined"]})

    def post(self, request):
        church = request.user.church
        upload = request.FILES.get("file")
        if not upload:
            messages.error(request, "Choose a file first.")
            return self.get(request)
        try:
            rows = list(read_rows(upload))
        except ValueError as error:
            messages.error(request, str(error))
            return self.get(request)

        model_fields = {f.name for f in Person._meta.get_fields()}
        existing = {(p.first_name.lower(), p.last_name.lower(), (p.phone or "").strip())
                    for p in Person.objects.filter(church=church)}
        created, skipped, errors = 0, [], []
        for number, r in rows:
            first = str(r.get("first_name") or "").strip()
            last = str(r.get("last_name") or "").strip()
            if not first and r.get("name"):
                parts = str(r["name"]).split()
                first, last = (parts[0], " ".join(parts[1:])) if parts else ("", "")
            if not first:
                errors.append(f"Row {number}: no name.")
                continue
            phone = str(r.get("phone") or "").strip()
            if (first.lower(), last.lower(), phone) in existing:
                skipped.append(f"{first} {last}".strip())
                continue
            status = str(r.get("status") or "").strip().lower().replace(" ", "_").replace("-", "_")
            if status not in Person.Status.values:
                status = Person.Status.MEMBER
            data = {"church": church, "first_name": first, "last_name": last, "phone": phone, "status": status}
            for field in ("whatsapp", "email", "address", "occupation"):
                if field in model_fields and r.get(field):
                    data[field] = str(r[field]).strip()
            for field in ("date_of_birth", "joined_on"):
                if field in model_fields and r.get(field):
                    parsed = _date(r[field])
                    if parsed:
                        data[field] = parsed
                    elif field == "date_of_birth":
                        errors.append(f"Row {number}: date of birth not understood, left blank.")
            try:
                with transaction.atomic():
                    Person.objects.create(**data)
                existing.add((first.lower(), last.lower(), phone))
                created += 1
            except Exception as error:  # one bad row must not stop the rest
                errors.append(f"Row {number}: {error}")
        messages.success(request, f"{created} people imported, {len(skipped)} already existed.")
        return render(request, self.template, {
            "fields": [], "done": True, "created": created, "skipped": skipped, "errors": errors})
