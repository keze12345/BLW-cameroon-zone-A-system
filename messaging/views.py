from urllib.parse import quote

from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.views.generic import FormView, TemplateView

from partnership.views import AccessMixin
from people.models import intl_digits

from .forms import ComposeForm
from .models import Message, Recipient


def personalise(body, person, sender):
    values = {
        "{first_name}": person.first_name,
        "{last_name}": person.last_name,
        "{name}": person.full_name,
        "{sender}": sender.first_name or sender.username,
    }
    for tag, value in values.items():
        body = body.replace(tag, value)
    return body


class MessageListView(AccessMixin, TemplateView):
    template_name = "messaging/list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["sent_messages"] = (
            Message.objects.filter(sender=self.request.user, church=self.scope.church)
            .annotate(total=Count("recipients"),
                      opened=Count("recipients", filter=Q(recipients__sent_at__isnull=False)))
            .order_by("-created_at", "-id")
        )
        return ctx


class ComposeView(AccessMixin, FormView):
    template_name = "messaging/compose.html"
    form_class = ComposeForm

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "scope": self.scope}

    def get_initial(self):
        initial = {"body": "Hello {first_name},\n\n\n\nGod bless you.\n{sender}"}
        ids = [int(i) for i in self.request.GET.getlist("person") if i.isdecimal()]
        if ids:
            initial.update(audience="selected", people=ids)
        return initial

    def form_valid(self, form):
        reachable = [(p, intl_digits(p.whatsapp or p.phone)) for p in form.recipients()]
        skipped = [p.full_name for p, phone in reachable if not phone]
        reachable = [(p, phone) for p, phone in reachable if phone]
        if not reachable:
            form.add_error(None, "Nobody in this selection has a phone or WhatsApp number.")
            return self.form_invalid(form)
        with transaction.atomic():
            message = Message.objects.create(
                church=self.scope.church, sender=self.request.user,
                title=form.cleaned_data["title"], body=form.cleaned_data["body"],
                audience=form.audience_label())
            Recipient.objects.bulk_create([
                Recipient(message=message, person=p, phone=phone,
                          text=personalise(message.body, p, self.request.user))
                for p, phone in reachable
            ])
        if skipped:
            self.request.session["skipped"] = skipped
        return redirect("messaging:queue", pk=message.pk)


class QueueView(AccessMixin, TemplateView):
    template_name = "messaging/queue.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        message = get_object_or_404(
            Message, pk=self.kwargs["pk"], sender=self.request.user, church=self.scope.church)
        recipients = message.recipients.select_related("person")
        ctx.update(
            msg=message,
            recipients=recipients,
            total=len(recipients),
            opened=sum(1 for r in recipients if r.sent_at),
            skipped=self.request.session.pop("skipped", []),
        )
        return ctx


class OpenWhatsAppView(AccessMixin, View):
    def post(self, request, pk):
        r = get_object_or_404(
            Recipient, pk=pk, message__sender=request.user, message__church=self.scope.church)
        r.text = request.POST.get("text", "").strip() or r.text
        r.sent_at = timezone.now()
        r.save(update_fields=["text", "sent_at"])
        return HttpResponseRedirect(f"https://wa.me/{r.phone}?text={quote(r.text, safe='')}")
