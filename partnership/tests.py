from django.test import TestCase

from accounts.models import User
from core.models import Church
from people.tests import make_person
from structure.models import Cell, CellMembership, SeniorCell

from .models import Arm, Partnership

PASSWORD = "pw12345!"


class PartnershipTests(TestCase):
    def setUp(self):
        church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_superuser("boss", password=PASSWORD, church=church)
        head = User.objects.create_user("head", password=PASSWORD, church=church, role=User.Role.MEMBER)
        User.objects.create_user("plain", password=PASSWORD, church=church, role=User.Role.MEMBER)
        leader = make_person(church, "Paul", "Ndifor", user=head)
        self.senior = SeniorCell.objects.create(church=church, name="Zion", leader=leader)
        self.cell = Cell.objects.create(church=church, name="Faith", leader=leader, senior_cell=self.senior)
        self.other = Cell.objects.create(church=church, name="Hope", leader=make_person(church, "Ruth", "Eyong"))
        self.grace = make_person(church)
        CellMembership.objects.create(cell=self.cell, person=self.grace)
        self.arm = Arm.objects.create(name="Healing School")

    def login(self, name):
        self.client.login(username=name, password=PASSWORD)

    def give(self, **extra):
        return self.client.post("/partnership/new/", {
            "arm": self.arm.pk, "amount": 5000, "date": "2026-12-01", **extra})

    def test_head_records_for_own_cell_only(self):
        self.login("head")
        self.give(person=self.grace.pk)
        self.give(cell=self.other.pk)
        self.assertEqual(Partnership.objects.count(), 0)
        self.give(person=self.grace.pk, cell=self.cell.pk)
        self.assertEqual(Partnership.objects.count(), 1)
        response = self.client.get("/partnership/?year=2026")
        senior_rows = response.context["sections"][1][1]
        self.assertEqual(senior_rows[0]["total"], 5000)
        for kind, pk in [("cell", self.cell.pk), ("senior_cell", self.senior.pk), ("person", self.grace.pk)]:
            self.assertEqual(self.client.get(f"/partnership/records/{kind}/{pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/partnership/records/cell/{self.other.pk}/").status_code, 404)

    def test_admin_records_only_outside_structures(self):
        self.login("boss")
        self.give(person=self.grace.pk, cell=self.cell.pk)
        self.assertEqual(Partnership.objects.count(), 0)
        self.give(person=self.grace.pk)
        self.assertEqual(Partnership.objects.count(), 1)

    def test_plain_member_is_refused(self):
        self.login("plain")
        self.assertEqual(self.client.get("/partnership/").status_code, 403)
