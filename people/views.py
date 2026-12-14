from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from core.permissions import ChurchScopedMixin, ChurchStaffRequiredMixin

from .forms import PersonForm, QuickFirstTimerForm
from .models import Person


class PersonListView(ChurchScopedMixin, ListView):
    model = Person
    paginate_by = 20
    template_name = "people/person_list.html"
    context_object_name = "people"

    def _filters(self):
        q = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "")
        if status not in Person.Status.values:
            status = ""
        return q, status

    def get_queryset(self):
        qs = super().get_queryset()
        q, status = self._filters()
        for term in q.split():
            qs = qs.filter(
                Q(first_name__icontains=term) | Q(last_name__icontains=term)
                | Q(phone__icontains=term) | Q(whatsapp__icontains=term)
                | Q(email__icontains=term)
            )
        if status:
            qs = qs.filter(status=status)
        elif not q:
            qs = qs.exclude(status=Person.Status.INACTIVE)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        q, status = self._filters()
        base = Person.objects.filter(church=self.request.user.church)
        raw = dict(base.order_by().values_list("status").annotate(n=Count("id")))
        active = sum(n for s, n in raw.items() if s != Person.Status.INACTIVE)

        def link(value):
            params = {}
            if value:
                params["status"] = value
            if q:
                params["q"] = q
            return "?" + urlencode(params) if params else "?"

        chips = [{"value": "", "label": "All active", "count": active, "url": link("")}]
        for value, label in Person.Status.choices:
            chips.append({"value": value, "label": label, "count": raw.get(value, 0), "url": link(value)})
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx.update(q=q, status=status, chips=chips, qs=params.urlencode())
        return ctx


class PersonDetailView(ChurchScopedMixin, DetailView):
    model = Person
    template_name = "people/person_detail.html"


class PersonFormMixin:
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["church"] = self.request.user.church
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        if getattr(self, "object", None):
            ctx["heading"] = f"Edit {self.object.full_name}"
            ctx["cancel_url"] = self.object.get_absolute_url()
        else:
            ctx["heading"] = "Add a person"
            ctx["cancel_url"] = reverse("people:list")
        return ctx


class PersonCreateView(ChurchStaffRequiredMixin, PersonFormMixin, CreateView):
    model = Person
    form_class = PersonForm
    template_name = "people/person_form.html"

    def form_valid(self, form):
        form.instance.church = self.request.user.church
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, f"{self.object.full_name} was added.")
        return response


class PersonUpdateView(ChurchScopedMixin, PersonFormMixin, UpdateView):
    model = Person
    form_class = PersonForm
    template_name = "people/person_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"{self.object.full_name} was updated.")
        return response


class FirstTimerQuickAddView(ChurchStaffRequiredMixin, PersonFormMixin, CreateView):
    model = Person
    form_class = QuickFirstTimerForm
    template_name = "people/first_timer_form.html"

    def form_valid(self, form):
        form.instance.church = self.request.user.church
        form.instance.created_by = self.request.user
        form.instance.status = Person.Status.FIRST_TIMER
        self.object = form.save()
        messages.success(self.request, f"{self.object.full_name} was registered as a first-timer.")
        if self.request.POST.get("next") == "again":
            return redirect("people:first_timer")
        return redirect(self.object)


class PersonStatusView(ChurchStaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        person = get_object_or_404(Person, pk=pk, church=request.user.church)
        new_status = request.POST.get("status")
        if new_status not in Person.Status.values:
            messages.error(request, "That stage is not valid.")
        else:
            person.status = new_status
            person.save(update_fields=["status", "updated_at"])
            messages.success(request, f"{person.full_name} is now: {person.get_status_display().lower()}.")
        return redirect(person)
