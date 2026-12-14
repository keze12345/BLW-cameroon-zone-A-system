import random
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.models import Church
from people.models import Person

DEMO_TAG = "[demo]"
FIRST = ["Grace", "Samuel", "Esther", "Joseph", "Mercy", "Daniel", "Blessing", "Emmanuel",
         "Faith", "Peter", "Ruth", "Collins", "Gift", "Brenda", "Elvis", "Nkem"]
LAST = ["Mensah", "Ndifor", "Tabi", "Fon", "Akwo", "Ngwa", "Tanyi", "Mbah", "Eyong",
        "Atabong", "Ewane", "Nkwenti"]
JOBS = ["Student", "Teacher", "Trader", "Nurse", "Engineer", "Driver", "Tailor", "Farmer"]


class Command(BaseCommand):
    help = "Create demo people so the screens have content (remove them with --clear)."

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="Remove demo people.")
        parser.add_argument("--count", type=int, default=30)

    def handle(self, *args, **options):
        church = Church.objects.order_by("id").first()
        if church is None:
            raise CommandError("Create a church first.")
        demo = Person.objects.filter(church=church, notes=DEMO_TAG)
        if options["clear"]:
            demo.delete()
            self.stdout.write(f"Removed demo people from {church}.")
            return

        random.seed(7)
        today = timezone.localdate()
        stages = ["first_timer", "new_convert", "member", "worker"]
        for _ in range(options["count"]):
            Person.objects.create(
                church=church,
                first_name=random.choice(FIRST),
                last_name=random.choice(LAST),
                gender=random.choice(["male", "female"]),
                marital_status=random.choice(["single", "married"]),
                occupation=random.choice(JOBS),
                phone="6" + "".join(random.choices("0123456789", k=8)),
                status=random.choices(stages, weights=[3, 2, 5, 2])[0],
                source=random.choice(["invited", "walk_in", "outreach", "online"]),
                joined_on=today - timedelta(days=random.randint(0, 120)),
                notes=DEMO_TAG,
            )
        self.stdout.write(f"Created {options['count']} demo people in {church}.")
        self.stdout.write("Remove them anytime with: python manage.py seed_demo --clear")
