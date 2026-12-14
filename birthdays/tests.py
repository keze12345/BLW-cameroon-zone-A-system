from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.models import Church
from people.models import Person
from people.tests import make_person
from structure.models import Cell, CellMembership, SeniorCell

PW = "pw12345!"


class BirthdayTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        today = timezone.localdate()
        dob = date(1990, today.month, min(today.day, 28))
        User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        lead_user = User.objects.create_user("lead", password=PW, church=self.church, role=User.Role.MEMBER)
        leader = make_person(self.church, "Lead", "Er", status=Person.Status.WORKER, user=lead_user)
        other = make_person(self.church, "Other", "Leader", status=Person.Status.WORKER)
        sc = SeniorCell.objects.create(church=self.church, name="Alpha SC")
        c1 = Cell.objects.create(church=self.church, senior_cell=sc, name="Faith", leader=leader)
        c2 = Cell.objects.create(church=self.church, senior_cell=sc, name="Grace", leader=other)
        self.a = make_person(self.church, "Birth", "Alpha", status=Person.Status.MEMBER,
                             date_of_birth=dob, phone="677000111")
        self.b = make_person(self.church, "Birth", "Bravo", status=Person.Status.MEMBER, date_of_birth=dob)
        CellMembership.objects.create(person=self.a, cell=c1)
        CellMembership.objects.create(person=self.b, cell=c2)

    def test_pastor_sees_everyone_and_wish_link(self):
        self.client.login(username="pastor", password=PW)
        r = self.client.get(reverse("birthdays:list"))
        self.assertContains(r, "Birth Alpha")
        self.assertContains(r, "Birth Bravo")
        self.assertContains(r, "wa.me/")

    def test_leader_sees_only_own_cell(self):
        self.client.login(username="lead", password=PW)
        r = self.client.get(reverse("birthdays:list"))
        self.assertContains(r, "Birth Alpha")
        self.assertNotContains(r, "Birth Bravo")

    def test_plain_member_forbidden(self):
        User.objects.create_user("plain", password=PW, church=self.church, role=User.Role.MEMBER)
        self.client.login(username="plain", password=PW)
        self.assertEqual(self.client.get(reverse("birthdays:list")).status_code, 403)
