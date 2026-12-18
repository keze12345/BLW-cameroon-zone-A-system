"""One reusable 'are you sure?' screen for deleting records safely."""
from django.apps import apps
from django.contrib import messages
from django.contrib.admin.utils import NestedObjects
from django.db import router, transaction
from django.db.models import ProtectedError
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.views.generic import TemplateView

from .permissions import STAFF_ROLES, ChurchStaffRequiredMixin

def _partnership_guard(obj):
    from finance.models import Transaction
    if Transaction.objects.filter(partnership=obj).exists():
        return ("This gift was recorded through Finance. To remove it, void the Finance entry. "
                "That removes this record too, so the two always agree.")
    return ""


def _cell_report_guard(obj):
    if obj.finance_entries.exclude(status="voided").exists():
        return ("Finance entries came from this report. Withdraw the approval first (or ask the pastor to "
                "void them if Finance has approved the money).")
    return ""


# key -> what it is, how it is scoped to a church, and the gentle alternative to deleting
REGISTRY = {
    "person": {"model": "people.Person", "church": "church", "noun": "person", "back": "people:list",
               "soft": ("status", "inactive"), "soft_label": "Deactivate", "login": "user"},
    "senior-cell": {"model": "structure.SeniorCell", "church": "church", "noun": "senior cell",
                    "back": "structure:overview", "soft": ("is_active", False), "soft_label": "Archive"},
    "cell": {"model": "structure.Cell", "church": "church", "noun": "cell",
             "back": "structure:overview", "soft": ("is_active", False), "soft_label": "Archive"},
    "department": {"model": "structure.Department", "church": "church", "noun": "department",
                   "back": "structure:departments", "soft": ("is_active", False), "soft_label": "Archive"},
    "batch": {"model": "foundation.Batch", "church": "church", "noun": "Foundation School batch",
              "back": "foundation:list"},
    "baptism": {"model": "baptism.Baptism", "church": "church", "noun": "baptism record",
                "back": "baptism:list"},
    "partnership": {"model": "partnership.Partnership", "church": "church", "noun": "partnership record",
                    "back": "partnership:summary", "guard": _partnership_guard},
    "arm": {"model": "partnership.Arm", "church": None, "noun": "partnership arm",
            "back": "partnership:arms", "soft": ("is_active", False), "soft_label": "Archive"},
    "message": {"model": "messaging.Message", "church": "church", "noun": "message",
                "back": "messaging:list"},
    "cell-report": {"model": "cellreports.CellReport", "church": "church", "noun": "cell report",
                    "back": "cellreports:list", "guard": _cell_report_guard},
}


class ConfirmDeleteView(ChurchStaffRequiredMixin, TemplateView):
    template_name = "core/confirm_delete.html"

    def load(self):
        entry = REGISTRY.get(self.kwargs["key"])
        if entry is None:
            raise Http404
        model = apps.get_model(entry["model"])
        scope = {entry["church"]: self.request.user.church} if entry.get("church") else {}
        obj = model.objects.filter(pk=self.kwargs["pk"], **scope).first()
        if obj is None:
            raise Http404
        return entry, obj

    @staticmethod
    def impact(obj):
        """What deleting would erase, and what (if anything) blocks it."""
        collector = NestedObjects(using=router.db_for_write(obj.__class__))
        collector.collect([obj])
        rows = [(str(m._meta.verbose_name_plural), len(items))
                for m, items in collector.data.items()
                if m is not obj.__class__ and not m._meta.auto_created and len(items)]
        rows.sort(key=lambda r: -r[1])
        blocked = {}
        for item in collector.protected:
            name = str(item._meta.verbose_name_plural)
            blocked[name] = blocked.get(name, 0) + 1
        return rows, sorted(blocked.items())

    @staticmethod
    def guard(entry, obj):
        fn = entry.get("guard")
        return fn(obj) if fn else ""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        entry, obj = self.load()
        reason = self.guard(entry, obj)
        if reason:
            messages.warning(self.request, reason)
        rows, blocked = self.impact(obj)
        soft = entry.get("soft")
        ctx.update(
            entry=entry, obj=obj, rows=rows, blocked=blocked,
            back=reverse(entry["back"]),
            soft_available=bool(soft) and getattr(obj, soft[0]) != soft[1],
            soft_done=bool(soft) and getattr(obj, soft[0]) == soft[1],
            soft_label=entry.get("soft_label", ""),
        )
        return ctx

    def post(self, request, *args, **kwargs):
        entry, obj = self.load()
        name, action = str(obj), request.POST.get("action")

        if action == "soft" and entry.get("soft"):
            field, value = entry["soft"]
            setattr(obj, field, value)
            obj.save(update_fields=[field])
            messages.success(request, f"{name} was {entry['soft_label'].lower()}d.")
            return redirect(entry["back"])

        if action == "delete":
            if request.POST.get("confirm") != "on":
                messages.error(request, "Tick the box to confirm that you want to delete this permanently.")
                return redirect(request.path)
            if self.impact(obj)[1]:
                messages.error(request, "Other records depend on this, so it cannot be deleted.")
                return redirect(request.path)
            reason = self.guard(entry, obj)
            if reason:
                messages.error(request, reason)
                return redirect(request.path)
            login = getattr(obj, entry["login"], None) if entry.get("login") else None
            if login and login.pk == request.user.pk:
                messages.error(request, "You cannot delete your own account.")
                return redirect(request.path)
            try:
                with transaction.atomic():
                    obj.delete()
                    if login and not login.is_superuser and login.role not in STAFF_ROLES:
                        login.delete()
            except ProtectedError:
                messages.error(request, "Other records depend on this, so it cannot be deleted.")
                return redirect(request.path)
            messages.success(request, f"{name} was deleted permanently.")
            return redirect(entry["back"])

        return redirect(request.path)
