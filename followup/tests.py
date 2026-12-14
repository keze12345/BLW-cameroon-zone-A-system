from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from attendance.models import Attendance, Service
from core.models import Church
from people.models import Person
from people.tests import make_person
from structure.models import Cell, CellMembership, SeniorCell

from .engine import refresh
from .models import FollowUp, FollowUpLog

PW = "pw12345!"


class FollowUpBase(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        self.today = timezone.localdate()
        self.pastor = User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.s1 = Service.objects.create(church=self.church, name="Sunday", date=self.today - timedelta(days=14))
        self.s2 = Service.objects.create(church=self.church, name="Sunday", date=self.today - timedelta(days=7))
        self.regular = make_person(self.church, "Regular", "Rita", status=Person.Status.MEMBER)
        for s in (self.s1, self.s2):
            Attendance.objects.create(service=s, person=self.regular, method="manual")

    def member(self, first, last, **kw):
        kw.setdefault("joined_on", self.today - timedelta(days=60))
        return make_person(self.church, first, last, status=kw.pop("status", Person.Status.MEMBER), **kw)


class EngineTests(FollowUpBase):
    def test_absent_member_is_flagged_but_regular_is_not(self):
        a = self.member("Absent", "Alpha")
        refresh(self.church)
        self.assertTrue(FollowUp.objects.filter(person=a, reason="absent").exists())
        self.assertFalse(FollowUp.objects.filter(person=self.regular).exists())

    def test_first_timer_who_never_returned_is_flagged(self):
        ft = self.member("Visit", "Once", status=Person.Status.FIRST_TIMER, joined_on=self.today - timedelta(days=30))
        refresh(self.church)
        fu = FollowUp.objects.get(person=ft)
        self.assertEqual(fu.reason, "first_timer")
        self.assertEqual(fu.missed, 2)

    def test_first_timer_who_came_back_is_not_flagged(self):
        ft = self.member("Visit", "Back", status=Person.Status.FIRST_TIMER, joined_on=self.today - timedelta(days=30))
        Attendance.objects.create(service=self.s2, person=ft, method="manual")
        refresh(self.church)
        self.assertFalse(FollowUp.objects.filter(person=ft).exists())

    def test_no_duplicates_on_repeat_refresh(self):
        self.member("Absent", "Alpha")
        refresh(self.church)
        refresh(self.church)
        self.assertEqual(FollowUp.objects.count(), 1)

    def test_nobody_flagged_with_too_few_services(self):
        Attendance.objects.filter(service=self.s1).delete()
        Service.objects.filter(pk=self.s1.pk).delete()
        self.member("Absent", "Alpha")
        refresh(self.church)
        self.assertEqual(FollowUp.objects.count(), 0)

    def test_case_closes_when_person_returns(self):
        a = self.member("Absent", "Alpha")
        refresh(self.church)
        s3 = Service.objects.create(church=self.church, name="Sunday", date=self.today)
        Attendance.objects.create(service=s3, person=a, method="manual")
        stats = refresh(self.church)
        fu = FollowUp.objects.get(person=a)
        self.assertEqual(fu.status, "returned")
        self.assertEqual(stats["returned"], 1)


class AccessTests(FollowUpBase):
    def setUp(self):
        super().setUp()
        sc = SeniorCell.objects.create(church=self.church, name="Alpha SC")
        self.lead_user = User.objects.create_user("lead", password=PW, church=self.church, role=User.Role.MEMBER)
        self.leader = make_person(self.church, "Lead", "Er", status=Person.Status.WORKER, user=self.lead_user)
        other_leader = make_person(self.church, "Other", "Leader", status=Person.Status.WORKER)
        c1 = Cell.objects.create(church=self.church, senior_cell=sc, name="Faith", leader=self.leader)
        c2 = Cell.objects.create(church=self.church, senior_cell=sc, name="Grace", leader=other_leader)
        self.a = self.member("Absent", "Alpha")
        self.b = self.member("Absent", "Bravo")
        CellMembership.objects.create(person=self.a, cell=c1)
        CellMembership.objects.create(person=self.b, cell=c2)

    def test_leader_sees_only_own_cell(self):
        self.client.login(username="lead", password=PW)
        r = self.client.get(reverse("followup:list"))
        self.assertContains(r, "Absent Alpha")
        self.assertNotContains(r, "Absent Bravo")

    def test_pastor_sees_everyone(self):
        self.client.login(username="pastor", password=PW)
        r = self.client.get(reverse("followup:list"))
        self.assertContains(r, "Absent Alpha")
        self.assertContains(r, "Absent Bravo")

    def test_leader_cannot_open_other_cells_case(self):
        self.client.login(username="lead", password=PW)
        self.client.get(reverse("followup:list"))
        other = FollowUp.objects.get(person=self.b)
        self.assertEqual(self.client.get(reverse("followup:detail", args=[other.pk])).status_code, 404)

    def test_plain_member_is_forbidden(self):
        User.objects.create_user("plain", password=PW, church=self.church, role=User.Role.MEMBER)
        self.client.login(username="plain", password=PW)
        self.assertEqual(self.client.get(reverse("followup:list")).status_code, 403)

    def test_logging_a_contact_updates_case(self):
        self.client.login(username="pastor", password=PW)
        self.client.get(reverse("followup:list"))
        fu = FollowUp.objects.get(person=self.a)
        r = self.client.post(reverse("followup:detail", args=[fu.pk]),
                             {"action": "call", "note": "Spoke to him", "status": "called"})
        self.assertEqual(r.status_code, 302)
        fu.refresh_from_db()
        self.assertEqual(fu.status, "called")
        self.assertEqual(FollowUpLog.objects.filter(followup=fu, note="Spoke to him").count(), 1)
        self.client.post(reverse("followup:detail", args=[fu.pk]), {"action": "note", "note": "", "status": "closed"})
        fu.refresh_from_db()
        self.assertEqual(fu.closed_on, self.today)
