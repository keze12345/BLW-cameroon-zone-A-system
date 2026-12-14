from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from attendance.models import Attendance, Service
from core.models import Church
from followup.engine import refresh
from people.models import Person
from structure.models import Cell, CellMembership

MARK = "DEMO-FOLLOWUP"


class Command(BaseCommand):
    help = "Create sample absent members and first-timers so the follow-up board has rows. Use --clear to remove them."

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true")

    def handle(self, *args, **opts):
        church = Church.objects.first()
        Person.objects.filter(church=church, notes=MARK).delete()
        Service.objects.filter(church=church, name="DEMO Sunday").delete()
        if opts["clear"]:
            self.stdout.write("Demo data removed.")
            return

        today = timezone.localdate()
        services = [
            Service.objects.create(church=church, name="DEMO Sunday", date=today - timedelta(days=d))
            for d in (14, 7, 0)
        ]
        cell = Cell.objects.filter(church=church, leader__isnull=False).first()

        def person(first, last, status, **kw):
            p = Person.objects.create(church=church, first_name=first, last_name=last,
                                      status=status, phone="677000000", notes=MARK,
                                      **{"joined_on": today - timedelta(days=60), **kw})
            if cell:
                CellMembership.objects.create(person=p, cell=cell)
            return p

        regular = person("Demo", "Regular", Person.Status.MEMBER)
        gone1 = person("Demo", "Missing-Two", Person.Status.MEMBER)
        gone2 = person("Demo", "Missing-Long", Person.Status.WORKER)
        ft1 = person("Demo", "FirstVisit", Person.Status.FIRST_TIMER, joined_on=today - timedelta(days=21))
        ft2 = person("Demo", "Returned", Person.Status.FIRST_TIMER, joined_on=today - timedelta(days=21))

        for s in services:
            Attendance.objects.create(service=s, person=regular, method="manual")
        Attendance.objects.create(service=services[0], person=gone1, method="manual")  # not since 14 days ago
        Attendance.objects.create(service=services[1], person=ft2, method="manual")    # came back

        stats = refresh(church)
        self.stdout.write(f"Demo created. Follow-up opened: {stats['opened']}. "
                          f"Expected 3 (Missing-Two, Missing-Long, FirstVisit). "
                          f"Cell used: {cell.name if cell else 'none (no cell with a leader yet)'}")
