from django import forms
from django.db.models import Q

from people.models import Person

from .models import Category, Transaction


from partnership.models import Arm  # noqa: E402
from structure.models import Cell  # noqa: E402


class TransactionForm(forms.ModelForm):
    class Meta:
        model = Transaction
        fields = ["category", "arm", "amount", "date", "method", "reference", "cell", "person",
                  "purpose", "note", "receipt"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.instance.church = user.church
        self.fields["category"].queryset = Category.objects.filter(church=user.church).filter(
            Q(is_active=True) | Q(pk=self.instance.category_id))
        person = self.fields["person"]
        person.queryset = Person.objects.filter(church=user.church)
        person.label_from_instance = lambda p: p.full_name
        person.required = False
        from partnership.models import Arm
        from structure.models import Cell
        from .services import ensure_categories
        ensure_categories(user.church)
        arm = self.fields["arm"]
        arm.queryset = Arm.objects.filter(Q(is_active=True) | Q(pk=self.instance.arm_id))
        arm.required = False
        arm.label = "Partnership arm"
        arm.help_text = "Local partnership maintains this church. Ministry partnership is for the wider ministry."
        cell = self.fields["cell"]
        cell.queryset = Cell.objects.filter(church=user.church).filter(
            Q(is_active=True) | Q(pk=self.instance.cell_id))
        cell.required = False
        cell.empty_label = "Directly to the church"
        cell.label = "Came through cell"

    def clean(self):
        data = super().clean()
        category = data.get("category")
        if category is not None:
            if category.is_partnership and not data.get("arm"):
                self.add_error("arm", "Choose the partnership arm. It decides whether this is local or ministry.")
            elif not category.is_partnership:
                data["arm"] = None
        return data


from .models import CountLine, CountSheet  # noqa: E402

SEED_SLOTS = 3


class CountSheetForm(forms.ModelForm):
    class Meta:
        model = CountSheet
        fields = ["service", "date", "counter_one", "counter_two", "method"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        from attendance.models import Service
        self.church = user.church
        self.fields["service"].queryset = Service.objects.filter(church=user.church).order_by("-date")[:30]
        self.fields["service"].required = False
        self.categories = list(Category.objects.filter(church=user.church, kind="income", is_active=True,
                                                       is_partnership=False))
        existing = {}
        if self.instance.pk:
            for l in self.instance.lines.all():
                existing.setdefault(l.category_id, []).append(l)
        self.rows = []
        for c in self.categories:
            slots = []
            for i in range(SEED_SLOTS if c.needs_purpose else 1):
                line = (existing.get(c.pk) or [None] * (i + 1))[i] if len(existing.get(c.pk, [])) > i else None
                a = forms.IntegerField(min_value=0, required=False, label=c.name,
                                       initial=line.amount if line else None,
                                       widget=forms.NumberInput(attrs={"placeholder": "FCFA"}))
                self.fields[f"amt_{c.pk}_{i}"] = a
                p = None
                if c.needs_purpose:
                    p = forms.CharField(max_length=120, required=False, label="Purpose",
                                        initial=line.purpose if line else "",
                                        widget=forms.TextInput(attrs={"placeholder": "Purpose, e.g. Church building"}))
                    self.fields[f"pur_{c.pk}_{i}"] = p
                slots.append((self[f"amt_{c.pk}_{i}"], self[f"pur_{c.pk}_{i}"] if p else None))
            self.rows.append((c, slots))

    def clean(self):
        data = super().clean()
        one, two = (data.get("counter_one") or "").strip(), (data.get("counter_two") or "").strip()
        if one and two and one.casefold() == two.casefold():
            self.add_error("counter_two", "Two different people must count.")
        if data.get("service"):
            data["date"] = data["service"].date
        self.lines = []
        for c in self.categories:
            for i in range(SEED_SLOTS if c.needs_purpose else 1):
                amt = data.get(f"amt_{c.pk}_{i}")
                pur = (data.get(f"pur_{c.pk}_{i}") or "").strip()
                if amt:
                    if c.needs_purpose and not pur:
                        self.add_error(f"pur_{c.pk}_{i}", "Say what this seed is for.")
                    self.lines.append((c, amt, pur))
        if not self.lines and not self.errors:
            self.add_error(None, "Enter at least one amount.")
        return data

    def save_lines(self, sheet):
        sheet.lines.all().delete()
        CountLine.objects.bulk_create(
            [CountLine(sheet=sheet, category=c, amount=a, purpose=p) for c, a, p in self.lines])
