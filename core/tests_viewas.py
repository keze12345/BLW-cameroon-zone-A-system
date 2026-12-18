from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from finance.models import Category
from people.models import Person
from people.tests import make_person

PW = "Strong#Pass2026"


class ViewAsChurchTests(TestCase):
    def setUp(self):
        self.zone = Church.objects.create(name="Zone A", level="zone")
        self.a = Church.objects.create(name="Campus A", parent=self.zone)
        other = Church.objects.create(name="Zone Z", level="zone")
        self.foreign = Church.objects.create(name="Foreign campus", parent=other)
        self.person = make_person(self.a, "Ada", "One")
        User.objects.create_user("pa", password=PW, church=self.a, role="pastor")
        User.objects.create_user("zonal", password=PW, church=self.zone, role="overseer")

    def enter(self):
        self.client.login(username="zonal", password=PW)
        return self.client.post(reverse("zone_view_church", args=[self.a.pk]))

    def test_overseer_sees_the_church_pages_with_a_banner(self):
        self.enter()
        r = self.client.get(reverse("home"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "read-only")
        self.assertContains(self.client.get(reverse("people:list")), "Ada")

    def test_nothing_can_be_changed_while_viewing(self):
        self.enter()
        r = self.client.post(reverse("finance:categories"), {"action": "add", "name": "Hack", "kind": "income"})
        self.assertEqual(r.status_code, 403)
        r = self.client.post(reverse("confirm_delete", args=["person", self.person.pk]),
                             {"action": "delete", "confirm": "on"})
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Person.objects.filter(pk=self.person.pk).exists())
        self.assertFalse(Category.objects.filter(name="Hack").exists())

    def test_even_a_hidden_write_on_a_page_view_is_rolled_back(self):
        self.assertEqual(Category.objects.filter(church=self.a).count(), 0)
        self.enter()
        self.assertEqual(self.client.get(reverse("finance:add")).status_code, 200)
        self.assertEqual(Category.objects.filter(church=self.a).count(), 0)

    def test_cannot_view_a_church_outside_the_zone(self):
        self.client.login(username="zonal", password=PW)
        r = self.client.post(reverse("zone_view_church", args=[self.foreign.pk]))
        self.assertEqual(r.status_code, 404)
        self.assertRedirects(self.client.get(reverse("home")), reverse("zone_dashboard"))

    def test_zone_pages_and_logout_still_work_while_viewing(self):
        self.enter()
        self.assertEqual(self.client.get(reverse("zone_dashboard")).status_code, 200)
        self.assertEqual(self.client.post(reverse("logout")).status_code, 302)

    def test_leaving_the_view_returns_to_the_zone(self):
        self.enter()
        self.client.post(reverse("zone_exit"))
        self.assertRedirects(self.client.get(reverse("home")), reverse("zone_dashboard"))

    def test_a_church_pastor_cannot_use_it(self):
        self.client.login(username="pa", password=PW)
        self.assertEqual(self.client.post(reverse("zone_view_church", args=[self.a.pk])).status_code, 403)
