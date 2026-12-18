from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from finance.models import Category
from people.tests import make_person

PW = "Strong#Pass2026"


class ZoneScreensTests(TestCase):
    def setUp(self):
        self.zone = Church.objects.create(name="Zone A", level="zone")
        self.group = Church.objects.create(name="Group 1", level="group", parent=self.zone)
        self.a = Church.objects.create(name="Campus A", parent=self.group)
        self.b = Church.objects.create(name="Campus B", parent=self.zone)
        other_zone = Church.objects.create(name="Zone Z", level="zone")
        self.foreign = Church.objects.create(name="Foreign campus", parent=other_zone)
        make_person(self.a, "Ada", "One")
        make_person(self.a, "Bob", "Two")
        User.objects.create_user("pa", password=PW, church=self.a, role="pastor")
        self.zonal = User.objects.create_user("zonal", password=PW, church=self.zone, role="overseer")
        self.g1 = User.objects.create_user("g1", password=PW, church=self.group, role="overseer")

    def login(self, name):
        self.client.login(username=name, password=PW)

    def test_overseer_lands_on_the_zone_dashboard(self):
        self.login("zonal")
        self.assertRedirects(self.client.get(reverse("home")), reverse("zone_dashboard"))

    def test_dashboard_compares_only_the_churches_below(self):
        self.login("zonal")
        r = self.client.get(reverse("zone_dashboard"))
        self.assertEqual(r.status_code, 200)
        names = [row["church"].name for row in r.context["rows"]]
        self.assertEqual(names, ["Campus A", "Campus B"])
        self.assertEqual(r.context["totals"]["people"], 2)
        self.assertContains(r, "Churches compared")

    def test_group_overseer_sees_only_the_group(self):
        self.login("g1")
        names = [row["church"].name for row in self.client.get(reverse("zone_dashboard")).context["rows"]]
        self.assertEqual(names, ["Campus A"])

    def test_church_pastor_is_kept_out(self):
        self.login("pa")
        self.assertEqual(self.client.get(reverse("zone_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("zone_churches")).status_code, 403)

    def test_creating_a_church_makes_the_pastor_login_and_categories(self):
        self.login("zonal")
        self.client.post(reverse("zone_churches"), {
            "name": "Campus C", "city": "Limbe", "pastor_username": "pastor_c", "pastor_password": PW})
        church = Church.objects.get(name="Campus C")
        self.assertEqual((church.parent, church.level), (self.zone, "church"))
        pastor = User.objects.get(username="pastor_c")
        self.assertEqual((pastor.church, pastor.role), (church, "pastor"))
        self.assertTrue(Category.objects.filter(church=church).exists())

    def test_group_overseer_creates_under_the_group(self):
        self.login("g1")
        self.client.post(reverse("zone_churches"), {
            "name": "Campus D", "city": "", "pastor_username": "pastor_d", "pastor_password": PW})
        self.assertEqual(Church.objects.get(name="Campus D").parent, self.group)

    def test_bad_input_is_refused(self):
        self.login("zonal")
        url = reverse("zone_churches")
        self.client.post(url, {"name": "campus a", "city": "", "pastor_username": "x1", "pastor_password": PW})
        self.client.post(url, {"name": "Campus E", "city": "", "pastor_username": "pa", "pastor_password": PW})
        self.client.post(url, {"name": "Campus F", "city": "", "pastor_username": "x2", "pastor_password": "12345"})
        self.assertEqual(Church.objects.filter(name__in=["Campus E", "Campus F"]).count(), 0)
        self.assertEqual(Church.objects.filter(name__iexact="campus a").count(), 1)
