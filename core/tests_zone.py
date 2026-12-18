from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from accounts.models import User
from core.models import Church
from core.permissions import is_overseer, visible_churches

PW = "pass12345!"


class ZoneTreeTests(TestCase):
    def setUp(self):
        self.zone = Church.objects.create(name="Zone A", level="zone")
        self.g1 = Church.objects.create(name="Group 1", level="group", parent=self.zone)
        self.g2 = Church.objects.create(name="Group 2", level="group", parent=self.zone)
        self.a = Church.objects.create(name="Campus A", parent=self.g1)
        self.b = Church.objects.create(name="Campus B", parent=self.g2)
        self.c = Church.objects.create(name="Campus C", parent=self.zone)  # no group
        self.loose = Church.objects.create(name="Loose")

    def test_levels_must_follow_the_order(self):
        for bad in (Church(name="x", level="church", parent=self.a),
                    Church(name="y", level="group"),
                    Church(name="z", level="zone", parent=self.g1)):
            with self.assertRaises(ValidationError):
                bad.full_clean()
        Church(name="ok", level="church", parent=self.zone).full_clean()

    def test_local_churches_below_each_node(self):
        names = lambda q: sorted(q.values_list("name", flat=True))
        self.assertEqual(names(self.zone.local_churches()), ["Campus A", "Campus B", "Campus C"])
        self.assertEqual(names(self.g1.local_churches()), ["Campus A"])
        self.assertEqual(names(self.a.local_churches()), ["Campus A"])

    def test_who_sees_what(self):
        zonal = User.objects.create_user("zonal", password=PW, church=self.zone, role="overseer")
        group = User.objects.create_user("g2", password=PW, church=self.g2, role="overseer")
        pastor = User.objects.create_user("pa", password=PW, church=self.a, role="pastor")
        self.assertTrue(is_overseer(zonal) and not is_overseer(pastor))
        self.assertEqual(visible_churches(zonal).count(), 3)
        self.assertEqual(list(visible_churches(group)), [self.b])
        self.assertEqual(list(visible_churches(pastor)), [self.a])

    def test_setup_zone_command(self):
        call_command("setup_zone", "--zone", "Zone Z", "--group", "Group Z", "--attach", "Loose",
                     "--overseer", "newboss", verbosity=0)
        loose = Church.objects.get(name="Loose")
        self.assertEqual(loose.parent.name, "Group Z")
        boss = User.objects.get(username="newboss")
        self.assertEqual((boss.role, boss.church.name), ("overseer", "Group Z"))
        self.assertFalse(boss.has_usable_password())
        call_command("setup_zone", "--zone", "Zone Z", "--group", "Group Z", verbosity=0)  # safe to repeat

    def test_setup_zone_refuses_to_convert_a_church_pastor(self):
        User.objects.create_user("pastor", password=PW, church=self.a, role="pastor")
        with self.assertRaises(CommandError):
            call_command("setup_zone", "--zone", "Zone A", "--overseer", "pastor", verbosity=0)
