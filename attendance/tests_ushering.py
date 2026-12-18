import datetime

from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from attendance.models import AttendanceSetup, Service, UsherDuty
from attendance.ushering import ushering_department
from core.models import Church
from people.tests import make_person
from structure.models import Department, DepartmentMembership

PW = "pass12345!"
PWU = "Gate-keeper-2026!"


class UsheringBase(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.pastor = Client(); self.pastor.login(username="pastor", password=PW)
        self.head_person = make_person(self.church, "Hannah", "Head")
        head_user = User.objects.create_user("head", password=PW, church=self.church, role=User.Role.MEMBER)
        self.head_person.user = head_user
        self.head_person.save()
        self.dept = Department.objects.create(church=self.church, name="Ushering", head=self.head_person)
        self.head = Client(); self.head.login(username="head", password=PW)
        self.ada = make_person(self.church, "Ada", "Obi")
        self.ben = make_person(self.church, "Ben", "Eto")
        for person in (self.ada, self.ben):
            DepartmentMembership.objects.create(department=self.dept, person=person)

    def appoint(self, client, person, username):
        client.post(reverse("attendance:ushers"), {"person": person.pk, "username": username, "password": PWU})
        return User.objects.get(username=username)


class DepartmentTests(UsheringBase):
    def test_detected_by_name_then_overridden_by_setting(self):
        self.assertEqual(ushering_department(self.church), self.dept)
        other = Department.objects.create(church=self.church, name="Hospitality")
        AttendanceSetup.objects.create(church=self.church, department=other)
        self.assertEqual(ushering_department(self.church), other)

    def test_pastor_can_set_it_but_head_cannot(self):
        other = Department.objects.create(church=self.church, name="Hospitality")
        self.assertEqual(self.head.post(reverse("attendance:ushers"),
                                        {"action": "set_department", "department": other.pk}).status_code, 403)
        self.pastor.post(reverse("attendance:ushers"), {"action": "set_department", "department": other.pk})
        self.assertEqual(AttendanceSetup.objects.get(church=self.church).department, other)


class HeadManagesServices(UsheringBase):
    def test_head_opens_the_tabs_other_members_cannot(self):
        for name in ["attendance:services", "attendance:ushers", "attendance:roster"]:
            self.assertEqual(self.head.get(reverse(name)).status_code, 200, name)
        User.objects.create_user("lead", password=PW, church=self.church, role=User.Role.UNIT_LEADER)
        other = Client(); other.login(username="lead", password=PW)
        self.assertEqual(other.get(reverse("attendance:services")).status_code, 403)

    def test_head_creates_bible_study_with_default_name_and_ushers(self):
        usher = self.appoint(self.head, self.ada, "ada.usher")
        self.head.post(reverse("attendance:services"),
                       {"action": "create", "kind": "midweek", "name": "", "date": "2026-12-16",
                        "is_open": "on", "usher": [usher.pk]})
        s = Service.objects.get(church=self.church)
        self.assertEqual((s.kind, s.name), ("midweek", "Bible Study"))
        self.assertEqual(list(s.duties.values_list("usher_id", flat=True)), [usher.pk])

    def test_special_meeting_needs_a_name(self):
        self.head.post(reverse("attendance:services"),
                       {"action": "create", "kind": "special", "name": "", "date": "2026-12-20", "is_open": "on"})
        self.assertEqual(Service.objects.count(), 0)
        self.head.post(reverse("attendance:services"),
                       {"action": "create", "kind": "special", "name": "Night of Glory", "date": "2026-12-20", "is_open": "on"})
        self.assertEqual(Service.objects.get().kind, "special")

    def test_quick_buttons_pick_the_right_weekday(self):
        for kind, weekday, name in [("sunday", 6, "Sunday Service"), ("midweek", 2, "Bible Study"), ("prayer", 4, "Prayer Meeting")]:
            resp = self.head.post(reverse("attendance:services"), {"action": "quick", "kind": kind})
            self.assertEqual(resp.status_code, 302)
            s = Service.objects.get(kind=kind)
            self.assertEqual((s.date.weekday(), s.name), (weekday, name))

    def test_head_can_only_appoint_department_members(self):
        outsider = make_person(self.church, "Eve", "Out")
        self.head.post(reverse("attendance:ushers"), {"person": outsider.pk, "username": "eve.u", "password": PWU})
        self.assertFalse(User.objects.filter(username="eve.u").exists())
        self.appoint(self.head, self.ada, "ada.usher")
        self.assertTrue(User.objects.filter(username="ada.usher").exists())


class CheckInRestrictionTests(UsheringBase):
    def setUp(self):
        super().setUp()
        self.a = self.appoint(self.pastor, self.ada, "ada.usher")
        self.b = self.appoint(self.pastor, self.ben, "ben.usher")
        self.service = Service.objects.create(church=self.church, name="Sunday Service",
                                              date=datetime.date(2026, 12, 13), is_open=True)

    def client_for(self, username):
        c = Client(); c.login(username=username, password=PWU); return c

    def test_without_a_roster_any_usher_can_check_in(self):
        self.assertEqual(self.client_for("ben.usher").get(reverse("attendance:desk")).status_code, 200)

    def test_with_a_roster_only_the_assigned_usher_can(self):
        UsherDuty.objects.create(service=self.service, usher=self.a)
        self.assertEqual(self.client_for("ada.usher").get(reverse("attendance:desk")).status_code, 200)
        self.assertEqual(self.client_for("ben.usher").get(reverse("attendance:desk")).status_code, 302)
        self.assertEqual(self.head.get(reverse("attendance:desk")).status_code, 200)
        self.assertEqual(self.pastor.get(reverse("attendance:desk")).status_code, 200)
