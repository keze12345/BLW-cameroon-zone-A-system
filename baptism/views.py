from django.db.models import Exists, OuterRef
from django.http import Http404
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from core.permissions import ChurchScopedMixin, ChurchStaffRequiredMixin
from foundation.models import Enrolment
from people.models import Person

from .forms import BaptismForm
from .models import Baptism


class BaptismListView(ChurchScopedMixin, ListView):
    model = Baptism
    template_name = "baptism/list.html"
    context_object_name = "records"

    def get_queryset(self):
        graduated = Enrolment.objects.filter(person=OuterRef("person"), status="graduated")
        return super().get_queryset().select_related("person").annotate(graduate=Exists(graduated))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        church, year = self.request.user.church, timezone.localdate().year
        ready = (Person.objects.filter(church=church, foundation_enrolments__status="graduated",
                                       baptism_record__isnull=True)
                 .exclude(status=Person.Status.INACTIVE).distinct())
        done = Baptism.objects.filter(church=church, status=Baptism.Status.BAPTISED, date__year=year)
        ctx.update(year=year, ready=ready, stats={
            "baptised": done.count(),
            "holy_ghost": done.filter(holy_ghost=True).count(),
            "scheduled": Baptism.objects.filter(church=church, status=Baptism.Status.SCHEDULED).count(),
            "waiting": ready.count()})
        return ctx


class BaptismFormMixin:
    model = Baptism
    form_class = BaptismForm
    template_name = "baptism/form.html"
    success_url = reverse_lazy("baptism:list")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "church": self.request.user.church}


class BaptismCreateView(ChurchStaffRequiredMixin, BaptismFormMixin, CreateView):
    def get_initial(self):
        initial = super().get_initial()
        pk = self.request.GET.get("person", "")
        if pk.isdigit():
            initial["person"] = int(pk)
        return initial


class BaptismUpdateView(ChurchScopedMixin, BaptismFormMixin, UpdateView):
    pass


class BaptismCertificateView(ChurchScopedMixin, DetailView):
    model = Baptism
    template_name = "baptism/certificate.html"
    context_object_name = "record"

    def get_queryset(self):
        return super().get_queryset().filter(status=Baptism.Status.BAPTISED).select_related("person")

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "church": self.request.user.church}
