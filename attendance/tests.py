from django.contrib.auth.models import Group
from django.test import TestCase

from accounts.models import User
from core.models import Church
from people.tests import make_person
from structure.models import Cell, CellMembership

from .models import Attendance, Badge, Service

PASSWORD = "pw12345!"


class AttendanceTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        users = {n: User.objects.create_user(n, password=PASSWORD, church=self.church, role=User.Role.MEMBER)
                 for n in ("usher", "head", "plain")}
        users["usher"].groups.add(Group.objects.create(name="Ushers"))
        User.objects.create_user("pastor", password=PASSWORD, church=self.church, role=User.Role.PASTOR)
        leader = make_person(self.church, "Paul", "Ndifor", user=users["head"])
        self.cell = Cell.objects.create(church=self.church, name="Faith", leader=leader)
        self.grace = make_person(self.church)
        CellMembership.objects.create(cell=self.cell, person=self.grace)
        self.badge = Badge.objects.create(person=self.grace)
        self.service = Service.objects.create(church=self.church)

    def login(self, name):
        self.client.login(username=name, password=PASSWORD)

    def test_scan_marks_once_and_leader_cannot_remove_it(self):
        self.login("usher")
        url = f"/attendance/scan/{self.badge.token}/"
        self.client.get(url)
        self.assertEqual(Attendance.objects.count(), 0)
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(Attendance.objects.count(), 1)
        self.login("head")
        self.client.post(f"/attendance/rollcall/cell/{self.cell.pk}/", {})
        self.assertEqual(Attendance.objects.count(), 1)

    def test_leader_can_tick_and_untick(self):
        self.login("head")
        url = f"/attendance/rollcall/cell/{self.cell.pk}/"
        self.client.post(url, {"present": [self.grace.pk]})
        self.assertEqual(Attendance.objects.count(), 1)
        self.client.post(url, {})
        self.assertEqual(Attendance.objects.count(), 0)

    def test_pages_and_permissions(self):
        self.login("pastor")
        for url in ["/attendance/", "/attendance/desk/", f"/attendance/{self.service.pk}/report/"]:
            self.assertEqual(self.client.get(url).status_code, 200)
        self.login("usher")
        self.assertEqual(self.client.get(f"/attendance/{self.service.pk}/report/").status_code, 403)
        self.login("plain")
        self.assertEqual(self.client.get("/attendance/").status_code, 403)

    def test_admin_sees_attendance_dashboard(self):
        Attendance.objects.create(service=self.service, person=self.grace, method="usher")
        self.login("pastor")
        context = self.client.get("/attendance/").context
        self.assertEqual(context["present"], 1)
        self.assertEqual(context["cell_rows"][0]["present"], 1)
