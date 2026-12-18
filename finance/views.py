import csv
import datetime
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from partnership.models import Partnership

from . import services
from .access import can_approve, can_use_finance, is_pastor
from .forms import TransactionForm
from .models import AuditLog, Period, Transaction

Status = Transaction.Status


def finance_only(view):
    @login_required
    @wraps(view)
    def wrapped(request, *a, **kw):
        if not can_use_finance(request.user):
            raise PermissionDenied
        return view(request, *a, **kw)
    return wrapped


def approver_only(view):
    @login_required
    @wraps(view)
    def wrapped(request, *a, **kw):
        if not can_approve(request.user):
            raise PermissionDenied
        return view(request, *a, **kw)
    return wrapped


def pastor_only(view):
    @login_required
    @wraps(view)
    def wrapped(request, *a, **kw):
        if not is_pastor(request.user):
            raise PermissionDenied
        return view(request, *a, **kw)
    return wrapped


def parse_month(data):
    try:
        y, m = map(int, data.get("month", "").split("-"))
        datetime.date(y, m, 1)
    except (ValueError, TypeError):
        t = timezone.localdate()
        y, m = t.year, t.month
    return y, m


def shift(y, m, delta):
    i = y * 12 + (m - 1) + delta
    return i // 12, i % 12 + 1


def ym(y, m):
    return f"{y}-{m:02d}"


def mine(request):
    return Transaction.objects.filter(church=request.user.church).select_related(
        "category", "person", "recorded_by", "arm", "cell")


def back_to(request, default="finance:list"):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return redirect(target)
    return redirect(default)


def filtered(request):
    y, m = parse_month(request.GET)
    month_qs = mine(request).filter(date__year=y, date__month=m)
    qs = month_qs
    kind, status = request.GET.get("kind", ""), request.GET.get("status", "")
    if kind in ("income", "expense"):
        qs = qs.filter(category__kind=kind)
    if status in Status.values:
        qs = qs.filter(status=status)
    scope = request.GET.get("scope", "")
    if scope in ("local", "ministry"):
        qs = qs.filter(arm__kind=scope)
    return y, m, month_qs, qs, kind, status


def sums(month_qs):
    rows = month_qs.filter(status=Status.APPROVED).order_by().values("category__kind").annotate(t=Sum("amount"))
    d = {r["category__kind"]: r["t"] for r in rows}
    return d.get("income", 0), d.get("expense", 0)


@finance_only
def entries(request):
    y, m, month_qs, qs, kind, status = filtered(request)
    income, expense = sums(month_qs)
    return render(request, "finance/list.html", {
        "rows": qs, "month": ym(y, m), "month_date": datetime.date(y, m, 1),
        "kind": kind, "status": status, "statuses": Status.choices, "scope": request.GET.get("scope", ""),
        "income": income, "expense": expense, "net": income - expense,
        "pending": month_qs.filter(status=Status.DRAFT).count(),
        "is_approver": can_approve(request.user), "is_pastor": is_pastor(request.user),
        "closed": Period.objects.filter(church=request.user.church, year=y, month=m, is_closed=True).exists(),
    })


def _safe(v):
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in "=+-@" else v


@finance_only
def export(request):
    y, m, _, qs, _, _ = filtered(request)
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="finance-{ym(y, m)}.csv"'
    w = csv.writer(resp)
    w.writerow(["Date", "Type", "Category", "Purpose", "Amount (FCFA)", "Method", "Reference",
                "Given by", "Note", "Status", "Recorded by", "Partnership arm", "Local or ministry",
                "Through cell"])
    for t in qs:
        w.writerow([t.date, t.category.kind, _safe(t.category.name), _safe(t.purpose), t.amount, t.method,
                    _safe(t.reference), _safe(t.person.full_name if t.person else ""),
                    _safe(t.note), t.status, _safe(t.recorded_by.get_username() if t.recorded_by else ""),
                    _safe(t.arm.name if t.arm else ""), t.arm.get_kind_display() if t.arm else "",
                    _safe(t.cell.name if t.cell else "")])
    return resp


def _fields(form):
    return {k: v for k, v in form.cleaned_data.items() if not (k == "receipt" and not v)}


@finance_only
def add(request):
    form = TransactionForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            services.record(request.user, **_fields(form))
        except ValidationError as e:
            form.add_error(None, "; ".join(e.messages))
        else:
            messages.success(request, "Entry recorded. It now awaits the pastor's approval.")
            return redirect("finance:list")
    return render(request, "finance/form.html", {"form": form, "title": "Record entry", **form_ctx(request)})


@finance_only
def edit(request, pk):
    t = get_object_or_404(mine(request), pk=pk)
    if t.status != Status.DRAFT:
        messages.info(request, "Only entries awaiting approval can be edited.")
        return redirect("finance:list")
    form = TransactionForm(request.POST or None, request.FILES or None, instance=t, user=request.user)
    if request.method == "POST" and form.is_valid():
        fresh = get_object_or_404(mine(request), pk=pk)  # untouched copy, so the audit "before" is true
        try:
            services.edit(request.user, fresh, **_fields(form))
        except ValidationError as e:
            form.add_error(None, "; ".join(e.messages))
        else:
            messages.success(request, "Entry updated.")
            return redirect("finance:list")
    return render(request, "finance/form.html", {"form": form, "title": "Edit entry", **form_ctx(request)})


@require_POST
@approver_only
def approve(request, pk):
    t = get_object_or_404(mine(request), pk=pk)
    try:
        services.approve(request.user, t)
        messages.success(request, "Entry approved.")
    except ValidationError as e:
        messages.error(request, "; ".join(e.messages))
    return back_to(request)


@require_POST
@pastor_only
def void(request, pk):
    t = get_object_or_404(mine(request), pk=pk)
    try:
        services.void(request.user, t, request.POST.get("reason"))
        messages.success(request, "Entry voided. It stays on record with your reason.")
    except ValidationError as e:
        messages.error(request, "; ".join(e.messages))
    return back_to(request)


def block(request, y, m):
    rows = (Transaction.objects.filter(church=request.user.church, status=Status.APPROVED,
                                       date__year=y, date__month=m)
            .values("category__kind", "category__name").annotate(t=Sum("amount"))
            .order_by("category__name"))
    out = {"income": [], "expense": []}
    for r in rows:
        out[r["category__kind"]].append((r["category__name"], r["t"]))
    inc = sum(t for _, t in out["income"])
    exp = sum(t for _, t in out["expense"])
    return out, inc, exp


@finance_only
def summary(request):
    y, m = parse_month(request.GET)
    out, inc, exp = block(request, y, m)
    py, pm = shift(y, m, -1)
    _, pinc, pexp = block(request, py, pm)
    ny, nm = shift(y, m, 1)
    church = request.user.church
    return render(request, "finance/summary.html", {
        **partnership_split(church, y, m),
        "month": ym(y, m), "month_date": datetime.date(y, m, 1),
        "prev": ym(py, pm), "next": ym(ny, nm),
        "income_rows": out["income"], "expense_rows": out["expense"],
        "income": inc, "expense": exp, "net": inc - exp,
        "prev_income": pinc, "prev_expense": pexp, "prev_net": pinc - pexp,
        "partnership": Partnership.objects.filter(church=church, date__year=y, date__month=m)
                       .aggregate(t=Sum("amount"))["t"] or 0,
        "pending": Transaction.objects.filter(church=church, date__year=y, date__month=m,
                                              status=Status.DRAFT).count(),
        "period": Period.objects.filter(church=church, year=y, month=m).first(),
        "seeds": list(Transaction.objects.filter(church=church, status=Status.APPROVED,
                      date__year=y, date__month=m, category__needs_purpose=True)
                      .values_list("purpose").annotate(t=Sum("amount")).order_by("purpose")),
        "is_approver": can_approve(request.user), "is_pastor": is_pastor(request.user),
    })


@require_POST
@pastor_only
def close(request):
    y, m = parse_month(request.POST)
    try:
        services.close_month(request.user, y, m)
        messages.success(request, f"{ym(y, m)} is closed.")
    except ValidationError as e:
        messages.error(request, "; ".join(e.messages))
    return redirect(f"{redirect('finance:summary').url}?month={ym(y, m)}")


@pastor_only
def audit(request):
    logs = AuditLog.objects.filter(church=request.user.church).select_related("user")[:200]
    return render(request, "finance/audit.html", {"logs": logs})


from django.db import transaction as dbtx  # noqa: E402

from .forms import CountSheetForm  # noqa: E402
from .models import CountSheet  # noqa: E402


@finance_only
def counts(request):
    sheets = CountSheet.objects.filter(church=request.user.church).prefetch_related("lines")[:60]
    return render(request, "finance/counts.html", {"sheets": sheets})


@finance_only
def count_edit(request, pk=None):
    sheet = None
    if pk:
        sheet = get_object_or_404(CountSheet.objects.filter(church=request.user.church), pk=pk)
        if sheet.status == CountSheet.Status.POSTED:
            return render(request, "finance/count_detail.html", {
                "sheet": sheet, "lines": sheet.lines.select_related("category"),
                "entries": sheet.transactions.select_related("category")})
    form = CountSheetForm(request.POST or None, instance=sheet, user=request.user)
    if request.method == "POST" and form.is_valid():
        with dbtx.atomic():
            s = form.save(commit=False)
            if not s.pk:
                s.church, s.created_by = request.user.church, request.user
            s.save()
            form.save_lines(s)
        if "post" in request.POST:
            try:
                services.post_sheet(request.user, s)
            except ValidationError as e:
                messages.error(request, "Saved as a draft, but not posted: " + "; ".join(e.messages))
                return redirect("finance:count_edit", pk=s.pk)
            messages.success(request, "Posted. The entries now await approval.")
            return redirect("finance:count_edit", pk=s.pk)
        messages.success(request, "Draft saved.")
        return redirect("finance:count_edit", pk=s.pk)
    return render(request, "finance/count_form.html", {"form": form, "sheet": sheet})


@require_POST
@finance_only
def count_discard(request, pk):
    sheet = get_object_or_404(CountSheet.objects.filter(church=request.user.church), pk=pk)
    if sheet.status != CountSheet.Status.DRAFT:
        messages.error(request, "A posted sheet cannot be discarded. Void its entries instead.")
        return redirect("finance:count_edit", pk=pk)
    sheet.delete()
    messages.success(request, "Draft discarded.")
    return redirect("finance:counts")


# ------------------------------------------------------------------ categories and the local / ministry split
from django.db.models import Count  # noqa: E402

from partnership.models import Arm  # noqa: E402

from .models import Category, CountLine  # noqa: E402


def form_ctx(request):
    ids = list(Category.objects.filter(church=request.user.church, is_partnership=True)
               .values_list("pk", flat=True))
    return {"partnership_ids": ids}


def partnership_split(church, y, m):
    approved = Transaction.objects.filter(church=church, status=Status.APPROVED,
                                          date__year=y, date__month=m, category__kind="income")
    labels = dict(Arm.Kind.choices)
    rows = list(approved.filter(category__is_partnership=True).values("arm__kind", "arm__name")
                .annotate(t=Sum("amount")).order_by("arm__kind", "arm__name"))
    cells = (approved.filter(cell__isnull=False).values("cell__senior_cell__name", "cell__name")
             .annotate(t=Sum("amount")).order_by("cell__senior_cell__name", "cell__name"))
    return {
        "arm_rows": [(labels.get(r["arm__kind"], "No arm chosen"), r["arm__name"] or "—", r["t"]) for r in rows],
        "local_total": sum(r["t"] for r in rows if r["arm__kind"] == Arm.Kind.LOCAL),
        "ministry_total": sum(r["t"] for r in rows if r["arm__kind"] == Arm.Kind.MINISTRY),
        "cell_rows": [(r["cell__senior_cell__name"] or "No senior cell", r["cell__name"], r["t"]) for r in cells],
    }


@finance_only
def categories(request):
    church = request.user.church
    if request.method == "POST":
        if not is_pastor(request.user):
            raise PermissionDenied
        post, action = request.POST, request.POST.get("action")
        name = " ".join(post.get("name", "").split())[:80]
        if action == "add":
            kind = post.get("kind")
            if kind not in ("income", "expense") or not name:
                messages.error(request, "Give the category a name and a type.")
            elif Category.objects.filter(church=church, kind=kind, name__iexact=name).exists():
                messages.error(request, f"{name} already exists.")
            else:
                Category.objects.create(church=church, kind=kind, name=name,
                                        needs_purpose="needs_purpose" in post,
                                        is_partnership=("is_partnership" in post and kind == "income"))
                messages.success(request, f"{name} added.")
        else:
            raw = str(post.get("category", ""))
            c = get_object_or_404(Category, pk=int(raw) if raw.isdigit() else 0, church=church)
            if action == "save":
                if not name:
                    messages.error(request, "Give the category a name.")
                elif Category.objects.filter(church=church, kind=c.kind, name__iexact=name).exclude(pk=c.pk).exists():
                    messages.error(request, f"{name} already exists.")
                else:
                    c.name = name
                    c.needs_purpose = "needs_purpose" in post
                    c.is_partnership = "is_partnership" in post and c.kind == "income"
                    c.save()
                    messages.success(request, f"{c.name} saved.")
            elif action == "toggle":
                c.is_active = not c.is_active
                c.save(update_fields=["is_active"])
                messages.success(request, f"{c.name} was {'restored' if c.is_active else 'archived'}.")
            elif action == "delete":
                if c.transactions.exists() or CountLine.objects.filter(category=c).exists():
                    messages.error(request, f"{c.name} already has entries, so it can only be archived.")
                else:
                    label = c.name
                    c.delete()
                    messages.success(request, f"{label} was deleted.")
        return redirect("finance:categories")
    return render(request, "finance/categories.html", {
        "rows": Category.objects.filter(church=church).annotate(n=Count("transactions")),
        "is_pastor": is_pastor(request.user),
    })


# ------------------------------------------------------------------ money that came through cells
import datetime as _dt  # noqa: E402
from collections import defaultdict  # noqa: E402


@finance_only
def from_cells(request):
    church = request.user.church
    today = _dt.date.today()
    try:
        y, m = (int(x) for x in request.GET.get("month", "").split("-"))
        _dt.date(y, m, 1)
    except (ValueError, TypeError):
        y, m = today.year, today.month
    entries = (Transaction.objects
               .filter(church=church, cell__isnull=False, category__kind="income",
                       date__year=y, date__month=m)
               .exclude(status=Status.VOIDED)
               .select_related("category", "cell__senior_cell", "arm"))
    rows, names = {}, set()
    for t in entries:
        r = rows.setdefault(t.cell_id, {
            "senior": t.cell.senior_cell.name if t.cell.senior_cell_id else "No senior cell",
            "cell": t.cell.name, "by": defaultdict(int),
            "local": 0, "ministry": 0, "approved": 0, "pending": 0})
        r["by"][t.category.name] += t.amount
        names.add(t.category.name)
        r["approved" if t.status == Status.APPROVED else "pending"] += t.amount
        if t.arm_id:
            r["local" if t.arm.kind == "local" else "ministry"] += t.amount
    cols = sorted(names)
    out = sorted(rows.values(), key=lambda r: (r["senior"], r["cell"]))
    totals = {"amounts": [0] * len(cols), "local": 0, "ministry": 0, "approved": 0, "pending": 0}
    for r in out:
        r["amounts"] = [r["by"].get(c, 0) for c in cols]
        totals["amounts"] = [a + b for a, b in zip(totals["amounts"], r["amounts"])]
        for k in ("local", "ministry", "approved", "pending"):
            totals[k] += r[k]
    return render(request, "finance/from_cells.html", {
        "rows": out, "cols": cols, "totals": totals, "month": f"{y:04d}-{m:02d}"})


# ------------------------------------------------------------------ which department is the finance department
from structure.models import Department, DepartmentMembership  # noqa: E402

from .models import AuditLog, FinanceSetup  # noqa: E402


@pastor_only
def setup(request):
    church = request.user.church
    current = FinanceSetup.objects.filter(church=church).select_related("department__head").first()
    if request.method == "POST":
        raw = str(request.POST.get("department", ""))
        dept = get_object_or_404(Department, pk=int(raw) if raw.isdigit() else 0, church=church)
        before = {"department": current.department.name} if current else {}
        obj, _ = FinanceSetup.objects.update_or_create(church=church, defaults={"department": dept})
        AuditLog.objects.create(church=church, user=request.user, action="setup", model="FinanceSetup",
                                object_id=obj.pk, before=before, after={"department": dept.name})
        messages.success(request, f"{dept.name} is now the finance department.")
        return redirect("finance:setup")
    return render(request, "finance/setup.html", {
        "current": current,
        "members": DepartmentMembership.objects.filter(department=current.department).count() if current else 0,
        "departments": Department.objects.filter(church=church, is_active=True)
                       .select_related("head").order_by("name"),
    })
