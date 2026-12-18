import datetime

from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from attendance.models import Attendance, Service, UsherDuty
from core.models import Church
from people.tests import make_person

PW = "pass12345!"
PWU = "Gate-keeper-2026!"


class Base(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        self.other = Church.objects.create(name="Church B", city="Douala")
        self.pastor = User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.client.login(username="pastor", password=PW)
        self.ada = make_person(self.church, "Ada", "Obi")
        self.ben = make_person(self.church, "Ben", "Eto")

    def add_usher(self, person, username="ada.usher"):
        return self.client.post(reverse("attendance:ushers"),
                                {"person": person.pk, "username": username, "password": PWU})


class ServiceTabTests(Base):
    def test_pages_open(self):
        for name in ["attendance:home", "attendance:services", "attendance:ushers",
                     "attendance:roster", "attendance:desk"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_create_opens_new_service_and_closes_others(self):
        old = Service.objects.create(church=self.church, name="Old", date=datetime.date(2026, 12, 6), is_open=True)
        self.client.post(reverse("attendance:services"),
                         {"action": "create", "name": "Sunday Service", "date": "2026-12-13", "is_open": "on"})
        new = Service.objects.get(name="Sunday Service")
        old.refresh_from_db()
        self.assertTrue(new.is_open)
        self.assertFalse(old.is_open)

    def test_duplicate_service_is_refused(self):
        data = {"action": "create", "name": "Sunday Service", "date": "2026-12-13", "is_open": "on"}
        self.client.post(reverse("attendance:services"), data)
        self.client.post(reverse("attendance:services"), data)
        self.assertEqual(Service.objects.filter(church=self.church).count(), 1)

    def test_next_sunday_button(self):
        self.client.post(reverse("attendance:services"), {"action": "next_sunday"})
        service = Service.objects.get(church=self.church)
        self.assertEqual(service.date.weekday(), 6)
        self.assertTrue(service.is_open)

    def test_edit_service(self):
        s = Service.objects.create(church=self.church, name="Sunday Service", date=datetime.date(2026, 12, 13))
        self.client.post(reverse("attendance:service_edit", args=[s.pk]),
                         {"name": "Second Service", "date": "2026-12-13", "is_open": "on"})
        s.refresh_from_db()
        self.assertEqual(s.name, "Second Service")

    def test_delete_needs_confirmation_and_erases_attendance(self):
        s = Service.objects.create(church=self.church, name="Sunday Service", date=datetime.date(2026, 12, 13))
        Attendance.objects.create(service=s, person=self.ada, method="usher")
        url = reverse("attendance:service_delete", args=[s.pk])
        self.client.post(url, {})
        self.assertTrue(Service.objects.filter(pk=s.pk).exists())
        self.client.post(url, {"confirm": "on"})
        self.assertFalse(Service.objects.filter(pk=s.pk).exists())
        self.assertEqual(Attendance.objects.count(), 0)

    def test_other_church_service_is_404(self):
        s = Service.objects.create(church=self.other, name="Sunday Service", date=datetime.date(2026, 12, 13))
        self.assertEqual(self.client.get(reverse("attendance:service_edit", args=[s.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("attendance:service_delete", args=[s.pk])).status_code, 404)


class UsherTabTests(Base):
    def test_appoint_member_creates_linked_login(self):
        self.add_usher(self.ada)
        user = User.objects.get(username="ada.usher")
        self.ada.refresh_from_db()
        self.assertEqual(self.ada.user_id, user.pk)
        self.assertTrue(user.groups.filter(name="Ushers").exists())
        usher = Client()
        self.assertTrue(usher.login(username="ada.usher", password=PWU))
        self.assertEqual(usher.get(reverse("attendance:desk")).status_code, 200)

    def test_usher_cannot_manage_services_ushers_or_roster(self):
        self.add_usher(self.ada)
        usher = Client()
        usher.login(username="ada.usher", password=PWU)
        for name in ["attendance:services", "attendance:ushers", "attendance:roster"]:
            self.assertEqual(usher.get(reverse(name)).status_code, 403, name)

    def test_taken_username_and_weak_password_are_refused(self):
        self.add_usher(self.ada)
        self.add_usher(self.ben)
        self.ben.refresh_from_db()
        self.assertIsNone(self.ben.user_id)
        self.client.post(reverse("attendance:ushers"),
                         {"person": self.ben.pk, "username": "ben.usher", "password": "123"})
        self.ben.refresh_from_db()
        self.assertIsNone(self.ben.user_id)

    def test_disable_enable_reset_remove(self):
        self.add_usher(self.ada)
        user = User.objects.get(username="ada.usher")
        url = reverse("attendance:ushers")
        self.client.post(url, {"action": "disable", "user": user.pk})
        self.assertFalse(Client().login(username="ada.usher", password=PWU))
        self.client.post(url, {"action": "enable", "user": user.pk})
        self.assertTrue(Client().login(username="ada.usher", password=PWU))
        self.client.post(url, {"action": "reset", "user": user.pk, "password": "Brand-new-pass-77!"})
        self.assertTrue(Client().login(username="ada.usher", password="Brand-new-pass-77!"))
        self.client.post(url, {"action": "remove", "user": user.pk})
        self.assertFalse(user.groups.filter(name="Ushers").exists())

    def test_staff_login_cannot_be_changed_from_here(self):
        from django.contrib.auth.models import Group
        self.pastor.groups.add(Group.objects.get_or_create(name="Ushers")[0])
        self.client.post(reverse("attendance:ushers"), {"action": "disable", "user": self.pastor.pk})
        self.pastor.refresh_from_db()
        self.assertTrue(self.pastor.is_active)


class RosterTests(Base):
    def test_assign_and_unassign_duty(self):
        self.add_usher(self.ada)
        user = User.objects.get(username="ada.usher")
        s = Service.objects.create(church=self.church, name="Sunday Service", date=datetime.date(2026, 12, 13))
        url = reverse("attendance:roster")
        self.client.post(url, {"service": s.pk, "usher": [user.pk, self.pastor.pk]})
        self.assertEqual(list(UsherDuty.objects.values_list("usher_id", flat=True)), [user.pk])
        self.client.post(url, {"service": s.pk})
        self.assertEqual(UsherDuty.objects.count(), 0)
