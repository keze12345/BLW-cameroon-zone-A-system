"""Build the zone tree and its overseer.

  python manage.py setup_zone --zone "BLW Cameroon Zone A" --group "Group 2" --attach "Campus A" --overseer zonal
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Church


class Command(BaseCommand):
    help = "Create the zone (and an optional group), attach churches to it, and set up the overseer login."

    def add_arguments(self, parser):
        parser.add_argument("--zone", required=True, help="Name of the zone")
        parser.add_argument("--group", help="Name of a group under the zone")
        parser.add_argument("--attach", action="append", default=[],
                            help="Existing church to place under the group (or the zone). Repeatable.")
        parser.add_argument("--overseer", help="Username of the zone (or group) overseer")

    @transaction.atomic
    def handle(self, *args, **opts):
        User = get_user_model()
        zone, _ = Church.objects.get_or_create(name=opts["zone"], defaults={"level": Church.Level.ZONE})
        if zone.level != Church.Level.ZONE:
            raise CommandError(f"{zone.name} already exists and is not a zone.")
        node = zone
        if opts["group"]:
            node, _ = Church.objects.get_or_create(
                name=opts["group"], defaults={"level": Church.Level.GROUP, "parent": zone})
            if node.level != Church.Level.GROUP or node.parent_id != zone.pk:
                raise CommandError(f"{node.name} already exists and is not a group of {zone.name}.")
        for name in opts["attach"]:
            church = Church.objects.filter(name=name, level=Church.Level.CHURCH).first()
            if church is None:
                raise CommandError(f"No local church called {name!r}.")
            church.parent = node
            church.full_clean()
            church.save(update_fields=["parent"])
            self.stdout.write(f"{church.name} now sits under {node.name}.")

        if opts["overseer"]:
            user = User.objects.filter(username=opts["overseer"]).first()
            if user is None:
                user = User(username=opts["overseer"])
                user.set_unusable_password()
                note = f"Set a password with:  python manage.py changepassword {user.username}"
            else:
                if user.is_superuser or (user.church_id and user.church.level == Church.Level.CHURCH
                                         and user.role in ("pastor", "secretary")):
                    raise CommandError(f"{user.username} runs a church. Use a separate login for the overseer.")
                note = ""
            user.role, user.church = User.Role.OVERSEER, node
            user.save()
            self.stdout.write(self.style.SUCCESS(f"{user.username} is now an overseer of {node.name}."))
            if note:
                self.stdout.write(note)
        self.stdout.write(self.style.SUCCESS("Zone tree is ready."))
