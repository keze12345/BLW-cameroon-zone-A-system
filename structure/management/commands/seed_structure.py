import random

from django.core.management.base import BaseCommand, CommandError

from core.models import Church
from people.models import Person
from structure.models import (
    Cell, CellMembership, Department, DepartmentMembership, SeniorCell,
)

DEMO_TAG = "[demo]"


class Command(BaseCommand):
    help = "Create demo senior cells, cells and departments (remove them with --clear)."

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="Remove the demo structure.")

    def handle(self, *args, **options):
        church = Church.objects.order_by("id").first()
        if church is None:
            raise CommandError("Create a church first.")

        if options["clear"]:
            for model in (Cell, SeniorCell, Department):
                model.objects.filter(church=church, description=DEMO_TAG).delete()
            self.stdout.write("Removed the demo structure.")
            return

        if SeniorCell.objects.filter(church=church, description=DEMO_TAG).exists():
            raise CommandError("Demo structure already exists. Run with --clear first.")
        pool = list(Person.objects.filter(church=church, status__in=["member", "worker"]).order_by("id"))
        if len(pool) < 15:
            raise CommandError("Not enough people. Run: python manage.py seed_demo")

        rng = random.Random(11)
        rng.shuffle(pool)
        take = iter(pool)

        senior = [
            SeniorCell.objects.create(church=church, name=name, leader=next(take), description=DEMO_TAG)
            for name in ("Alpha Senior Cell", "Beta Senior Cell")
        ]
        teachers = [next(take) for _ in range(3)]
        cells = []
        for index, name in enumerate(["Grace", "Faith", "Hope", "Love", "Joy", "Peace"]):
            cells.append(Cell.objects.create(
                church=church, senior_cell=senior[index % 2], name=f"{name} Cell",
                leader=next(take), bible_teacher=teachers[index % 3], description=DEMO_TAG,
            ))

        leader_ids = {cell.leader_id for cell in cells}
        everyone = [
            p for p in Person.objects.filter(church=church).exclude(status="inactive")
            if p.pk not in leader_ids
        ]
        rng.shuffle(everyone)
        spare = iter(everyone)
        for cell in cells:
            CellMembership.objects.create(person=cell.leader, cell=cell)
            for _ in range(4):
                person = next(spare, None)
                if person:
                    CellMembership.objects.create(person=person, cell=cell)

        for name in ("Ushering", "Choir", "Media", "Protocol"):
            department = Department.objects.create(
                church=church, name=name, head=next(take), description=DEMO_TAG,
            )
            for person in rng.sample(everyone, 4):
                DepartmentMembership.objects.create(
                    department=department, person=person,
                    role=rng.choice(["assistant", "member", "member"]),
                )

        self.stdout.write("Created 2 senior cells, 6 cells and 4 departments.")
        self.stdout.write("Remove them anytime with: python manage.py seed_structure --clear")
