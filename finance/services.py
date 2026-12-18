"""All changes to money go through here, so every one is audited."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction as db
from django.utils import timezone

from .access import can_approve, can_use_finance, is_pastor
from .models import AuditLog, Period, Transaction, period_is_closed


def _snap(t):
    return {"date": str(t.date), "category": t.category.name, "amount": t.amount,
            "method": t.method, "reference": t.reference, "person": t.person_id,
            "note": t.note, "purpose": t.purpose, "status": t.status,
            "arm": t.arm_id, "cell": t.cell_id}


def _log(user, action, obj, before=None, after=None):
    AuditLog.objects.create(church_id=obj.church_id, user=user, action=action,
                            model=type(obj).__name__, object_id=obj.pk,
                            before=before or {}, after=after or {})


@db.atomic
def record(user, **fields):
    if not can_use_finance(user):
        raise PermissionDenied
    t = Transaction(church=user.church, recorded_by=user, **fields)
    t.full_clean()
    t.save()
    _log(user, "create", t, after=_snap(t))
    return t


@db.atomic
def edit(user, t, **changes):
    if not can_use_finance(user) or t.church_id != user.church_id:
        raise PermissionDenied
    if t.status != Transaction.Status.DRAFT:
        raise ValidationError("Only entries awaiting approval can be edited. Void and re-enter instead.")
    if period_is_closed(t.church_id, t.date):
        raise ValidationError("That month is closed. Record a correction in the current month.")
    before = _snap(t)
    for k, v in changes.items():
        setattr(t, k, v)
    t.full_clean()
    t.save()
    _log(user, "edit", t, before, _snap(t))
    return t


@db.atomic
def approve(user, t):
    if not can_approve(user) or t.church_id != user.church_id:
        raise PermissionDenied
    if t.recorded_by_id == user.pk:
        raise ValidationError("You cannot approve an entry you recorded yourself.")
    if t.status != Transaction.Status.DRAFT:
        raise ValidationError("Only entries awaiting approval can be approved.")
    before = _snap(t)
    if t.category.is_partnership and not (t.arm_id and (t.person_id or t.cell_id)):
        raise ValidationError("A partnership entry needs an arm and a member or a cell before it can be approved.")
    t.status, t.approved_by, t.approved_at = Transaction.Status.APPROVED, user, timezone.now()
    t.save(update_fields=["status", "approved_by", "approved_at"])
    if t.category.is_partnership:
        _make_partnership(t)
    _log(user, "approve", t, before, _snap(t))
    return t


@db.atomic
def void(user, t, reason):
    if not is_pastor(user) or t.church_id != user.church_id:
        raise PermissionDenied
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Give a reason for voiding.")
    if t.status == Transaction.Status.VOIDED:
        raise ValidationError("Already voided.")
    if period_is_closed(t.church_id, t.date):
        raise ValidationError("That month is closed. Record a correction in the current month.")
    before = _snap(t)
    t.status, t.void_reason = Transaction.Status.VOIDED, reason
    t.voided_by, t.voided_at = user, timezone.now()
    t.save(update_fields=["status", "void_reason", "voided_by", "voided_at"])
    if t.partnership_id:
        t.partnership.delete()
    _log(user, "void", t, before, _snap(t))
    return t


@db.atomic
def close_month(user, year, month):
    if not is_pastor(user):
        raise PermissionDenied
    pending = Transaction.objects.filter(church=user.church, date__year=year, date__month=month,
                                         status=Transaction.Status.DRAFT).count()
    if pending:
        raise ValidationError(f"{pending} entries still await approval.")
    p, _ = Period.objects.get_or_create(church=user.church, year=year, month=month)
    p.is_closed, p.closed_by, p.closed_at = True, user, timezone.now()
    p.save()
    _log(user, "close_month", p, after={"period": str(p)})
    return p


from .models import CountSheet  # noqa: E402


@db.atomic
def post_sheet(user, sheet):
    """Turn a count sheet into finance entries awaiting approval. All or nothing."""
    if not can_use_finance(user) or sheet.church_id != user.church_id:
        raise PermissionDenied
    sheet = CountSheet.objects.select_for_update().get(pk=sheet.pk)
    if sheet.status != CountSheet.Status.DRAFT:
        raise ValidationError("This sheet is already posted.")
    one, two = sheet.counter_one.strip().casefold(), sheet.counter_two.strip().casefold()
    if not one or not two or one == two:
        raise ValidationError("Two different people must count.")
    lines = list(sheet.lines.select_related("category"))
    if not lines:
        raise ValidationError("Nothing was counted.")
    for l in lines:
        record(user, category=l.category, amount=l.amount, date=sheet.date, method=sheet.method,
               service=sheet.service, purpose=l.purpose, note=f"Count sheet #{sheet.pk}",
               count_sheet=sheet)
    sheet.status, sheet.posted_by, sheet.posted_at = CountSheet.Status.POSTED, user, timezone.now()
    sheet.save(update_fields=["status", "posted_by", "posted_at"])
    _log(user, "post_count", sheet,
         after={"date": str(sheet.date), "total": sum(l.amount for l in lines),
                "counters": [sheet.counter_one, sheet.counter_two]})
    return sheet


# ------------------------------------------------------------------ cell reports -> finance
from .models import Category  # noqa: E402

CELL_MONEY = [
    # report field, category name if we must create it, accepted names, flags
    ("offerings", "Offerings", ("offerings", "offering"), {}),
    ("tithes", "Tithes", ("tithes", "tithe"), {}),
    ("thanksgiving", "Thanksgiving", ("thanksgiving",), {}),
    ("first_fruit", "First fruits", ("first fruits", "first fruit", "firstfruits"), {}),
    ("seed", "Special seeds", ("special seeds", "special seed", "seeds", "seed"), {"needs_purpose": True}),
]


def _income_category(church, label, aliases, **flags):
    qs = Category.objects.filter(church=church, kind="income", is_active=True)
    if flags.get("is_partnership"):
        found = qs.filter(is_partnership=True).first()
    elif flags.get("needs_purpose"):
        found = qs.filter(needs_purpose=True, is_partnership=False).first()
    else:
        found = next((c for c in qs if c.name.strip().lower() in aliases), None)
    if found:
        return found
    return Category.objects.get_or_create(church=church, kind="income", name=label, defaults=flags)[0]


@db.atomic
def post_cell_report(report, by=None):
    """Turn an approved cell report into Finance entries awaiting approval. Safe to call twice."""
    from partnership.models import Partnership

    if report.finance_entries.exclude(status=Transaction.Status.VOIDED).exists():
        return []
    church = report.church
    day = report.finance_date_submitted or report.date
    if period_is_closed(church.pk, day):
        day = timezone.localdate()
    note = f"{report.cell.name} cell report, {report.date:%d %b %Y}"[:255]
    made = []

    def add(category, amount, **extra):
        t = Transaction(church=church, category=category, amount=amount, date=day,
                        method=Transaction.Method.CASH, reference=f"Cell report {report.pk}",
                        note=note, cell=report.cell, cell_report=report, recorded_by=None, **extra)
        t.full_clean()
        t.save()
        _log(by, "create", t, after=_snap(t))
        made.append(t)

    for field, label, aliases, flags in CELL_MONEY:
        amount = getattr(report, field)
        if amount > 0:
            extra = {"purpose": f"From {report.cell.name} cell report"[:120]} if field == "seed" else {}
            add(_income_category(church, label, aliases, **flags), amount, **extra)

    pcat = None
    for line in report.partnerships.select_related("arm"):
        if line.amount <= 0:
            continue
        pcat = pcat or _income_category(church, "Partnership", ("partnership",), is_partnership=True)
        add(pcat, line.amount, arm=line.arm)
    return made


@db.atomic
def withdraw_cell_report(report, by=None):
    """Called when the senior cell leader withdraws approval. Voids entries still awaiting approval."""
    from partnership.models import Partnership

    entries = list(report.finance_entries.exclude(status=Transaction.Status.VOIDED).select_related("category"))
    if any(t.status == Transaction.Status.APPROVED for t in entries):
        raise ValidationError("Finance has already approved money from this report. "
                              "Ask the pastor to void those entries first.")
    for t in entries:
        before = _snap(t)
        t.status = Transaction.Status.VOIDED
        t.voided_at = timezone.now()
        t.void_reason = "Cell report approval withdrawn"
        t.save(update_fields=["status", "voided_at", "void_reason"])
        _log(by, "void", t, before, _snap(t))
        if t.partnership_id:
            Partnership.objects.filter(pk=t.partnership_id).delete()
    return entries


# ------------------------------------------------------------------ categories, partnership, cell reports
WANTED = [("Tithes", False, False), ("Offerings", False, False), ("First fruit", False, False),
          ("Thanksgiving", False, False), ("Special seed", True, False), ("Partnership", False, True)]


def _norm(name):
    n = " ".join(name.lower().split())
    return n[:-1] if n.endswith("s") else n


def ensure_categories(church):
    """Finds the church's existing income categories (plural or singular) and creates only what is missing."""
    from .models import Category
    existing = {_norm(c.name): c for c in Category.objects.filter(church=church, kind="income")}
    out = {}
    for name, needs_purpose, is_partnership in WANTED:
        c = existing.get(_norm(name))
        if c is None:
            c = Category.objects.create(church=church, kind="income", name=name,
                                        needs_purpose=needs_purpose, is_partnership=is_partnership)
        else:
            changed = []
            if needs_purpose and not c.needs_purpose:
                c.needs_purpose = True; changed.append("needs_purpose")
            if is_partnership and not c.is_partnership:
                c.is_partnership = True; changed.append("is_partnership")
            if changed:
                c.save(update_fields=changed)
        out[name] = c
    return out


def _make_partnership(t):
    """The Partnership module reads this record, so the money is counted once."""
    from partnership.models import Partnership
    p = Partnership.objects.create(church_id=t.church_id, arm=t.arm, person=t.person, cell=t.cell,
                                   amount=t.amount, date=t.date, note=t.note or "From finance",
                                   recorded_by=t.recorded_by)
    t.partnership = p
    t.save(update_fields=["partnership"])


@db.atomic
def _old_post_cell_report(report):
    """An approved cell report becomes draft finance entries, once. Returns how many were made."""
    if Transaction.objects.filter(cell_report=report).exists():
        return 0
    cats = ensure_categories(report.church)
    date = report.finance_date_submitted or report.date
    if period_is_closed(report.church_id, date):
        date = timezone.localdate()
    note = f"Cell report: {report.cell.name}, {report.date:%d %b %Y}"
    made = []

    def add(cat, amount, arm=None, purpose=""):
        if amount and amount > 0:
            made.append(Transaction.objects.create(
                church=report.church, category=cat, amount=amount, date=date, purpose=purpose, arm=arm,
                cell=report.cell, cell_report=report, recorded_by=report.created_by, note=note))

    for field, name in (("tithes", "Tithes"), ("offerings", "Offerings"),
                        ("first_fruit", "First fruit"), ("thanksgiving", "Thanksgiving")):
        add(cats[name], getattr(report, field))
    add(cats["Special seed"], report.seed, purpose="Cell seed")
    for rp in report.partnerships.select_related("arm"):
        add(cats["Partnership"], rp.amount, arm=rp.arm)
    if made:
        AuditLog.objects.create(church_id=report.church_id, user=None, action="cell_post", model="CellReport",
                                object_id=report.pk, after={"entries": len(made), "total": sum(t.amount for t in made)})
    return len(made)


@db.atomic
def _old_unpost_cell_report(report):
    """Undoing an approval removes its draft entries, unless finance already acted on some."""
    entries = Transaction.objects.filter(cell_report=report)
    if entries.exclude(status=Transaction.Status.DRAFT).exists():
        raise ValidationError("Finance has already approved or voided entries from this report. "
                              "Ask the pastor to void them first.")
    count = entries.count()
    if count:
        entries.delete()
        AuditLog.objects.create(church_id=report.church_id, user=None, action="cell_unpost", model="CellReport",
                                object_id=report.pk, after={"entries": count})
