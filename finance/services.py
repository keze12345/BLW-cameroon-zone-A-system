"""All changes to money go through here, so every one is audited."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction as db
from django.utils import timezone

from .access import can_approve, can_use_finance, is_pastor
from .models import AuditLog, Period, Transaction, period_is_closed


def _snap(t):
    return {"date": str(t.date), "category": t.category.name, "amount": t.amount,
            "method": t.method, "reference": t.reference, "person": t.person_id,
            "note": t.note, "purpose": t.purpose, "status": t.status}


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
    t.status, t.approved_by, t.approved_at = Transaction.Status.APPROVED, user, timezone.now()
    t.save(update_fields=["status", "approved_by", "approved_at"])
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
