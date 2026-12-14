from .models import ClassAttendance, ClassSession


def ensure_sessions(batch):
    """Make sure Class 1..N exist. The first time a batch gets sessions, tick classes 1..k for
    anyone who already had classes_attended = k, so old registers are not lost."""
    have = set(batch.sessions.values_list("number", flat=True))
    first_time = not have
    missing = [n for n in range(1, batch.total_classes + 1) if n not in have]
    if missing:
        ClassSession.objects.bulk_create([ClassSession(batch=batch, number=n) for n in missing])
    if first_time:
        by_number = {s.number: s for s in batch.sessions.all()}
        marks = [ClassAttendance(session=by_number[n], enrolment=e)
                 for e in batch.enrolments.all()
                 for n in range(1, min(e.classes_attended, batch.total_classes) + 1)]
        ClassAttendance.objects.bulk_create(marks, ignore_conflicts=True)
    return list(batch.sessions.filter(number__lte=batch.total_classes))
