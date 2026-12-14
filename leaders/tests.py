from django.test import TestCase

from accounts.models import User
from core.models import Church
from people.models import Person
from people.tests import make_person
from structure.models import Cell, CellMembership

PASSWORD = "pw12345!"


class LeaderTests(TestCase):
    def setUp(self):
        church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_superuser("boss", password=PASSWORD, church=church)
        head = User.objects.create_user("head", password=PASSWORD, church=church, role=User.Role.MEMBER)
        leader = make_person(church, "Paul", "Ndifor", user=head)
        self.ruth = make_person(church, "Ruth", "Eyong")
        self.cell = Cell.objects.create(church=church, name="Faith", leader=leader)
        self.other = Cell.objects.create(church=church, name="Hope", leader=self.ruth)

    def test_leader_adds_and_removes_a_member(self):
        self.client.login(username="head", password=PASSWORD)
        self.client.post(f"/leaders/cell/{self.cell.pk}/new/", {
            "first_name": "Grace", "last_name": "Mensah", "phone": "677123456",
            "gender": Person._meta.get_field("gender").choices[0][0]})
        grace = Person.objects.get(first_name="Grace")
        self.assertContains(self.client.get("/leaders/"), "Grace Mensah")
        self.client.post(f"/leaders/cell/{self.cell.pk}/remove/{grace.pk}/")
        self.assertFalse(CellMembership.objects.filter(person=grace).exists())
        self.assertTrue(Person.objects.filter(pk=grace.pk).exists())

    def test_leader_cannot_touch_another_cell_or_logins(self):
        self.client.login(username="head", password=PASSWORD)
        self.assertEqual(self.client.get(f"/leaders/cell/{self.other.pk}/new/").status_code, 404)
        self.assertEqual(self.client.get("/leaders/logins/").status_code, 403)

    def test_admin_creates_a_login(self):
        self.client.login(username="boss", password=PASSWORD)
        self.assertEqual(self.client.get("/leaders/logins/").status_code, 200)
        self.client.post("/leaders/logins/", {
            "person": self.ruth.pk, "username": "ruth", "password": "Grace-and-Truth-2026"})
        self.ruth.refresh_from_db()
        self.assertEqual(self.ruth.user.username, "ruth")
