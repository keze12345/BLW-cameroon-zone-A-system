from django.contrib.auth import authenticate
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church

PW = "Strong#Pass2026"
NEW = "Another#Pass2027"


class ZoneLoginsTests(TestCase):
    def setUp(self):
        self.zone = Church.objects.create(name="Zone A", level="zone")
        self.a = Church.objects.create(name="Campus A", parent=self.zone)
        self.b = Church.objects.create(name="Campus B", parent=self.zone)   # no pastor yet
        other = Church.objects.create(name="Zone Z", level="zone")
        self.foreign = Church.objects.create(name="Foreign campus", parent=other)
        self.pa = User.objects.create_user("pa", password=PW, church=self.a, role="pastor")
        self.sec = User.objects.create_user("sec", password=PW, church=self.a, role="secretary")
        self.foreign_pastor = User.objects.create_user("fp", password=PW, church=self.foreign, role="pastor")
        self.zonal = User.objects.create_user("zonal", password=PW, church=self.zone, role="overseer")
        self.client.login(username="zonal", password=PW)

    def post(self, **data):
        return self.client.post(reverse("zone_logins"), data)

    def test_page_lists_only_logins_below_the_zone(self):
        r = self.client.get(reverse("zone_logins"))
        self.assertContains(r, "pa")
        self.assertContains(r, "sec")
        self.assertNotContains(r, "Foreign campus")
        self.assertNotContains(r, ">fp<")

    def test_reset_password(self):
        self.post(action="reset", user=self.pa.pk, password=NEW)
        self.assertIsNotNone(authenticate(username="pa", password=NEW))
        self.post(action="reset", user=self.pa.pk, password="12345")
        self.assertIsNotNone(authenticate(username="pa", password=NEW))   # weak password refused

    def test_disable_and_enable(self):
        self.post(action="toggle", user=self.pa.pk)
        self.assertIsNone(authenticate(username="pa", password=PW))
        self.post(action="toggle", user=self.pa.pk)
        self.assertIsNotNone(authenticate(username="pa", password=PW))

    def test_add_a_login_for_a_church(self):
        self.post(action="add", church=self.b.pk, role="pastor", username="pb", password=NEW)
        u = User.objects.get(username="pb")
        self.assertEqual((u.church, u.role), (self.b, "pastor"))
        self.post(action="add", church=self.b.pk, role="pastor", username="PB", password=NEW)   # taken
        self.assertEqual(User.objects.filter(username__iexact="pb").count(), 1)

    def test_cannot_touch_other_zones_or_overseers(self):
        self.assertEqual(self.post(action="reset", user=self.foreign_pastor.pk, password=NEW).status_code, 404)
        self.assertEqual(self.post(action="toggle", user=self.zonal.pk).status_code, 404)
        self.assertEqual(self.post(action="add", church=self.foreign.pk, role="pastor",
                                   username="zz", password=NEW).status_code, 404)

    def test_church_pastor_is_kept_out(self):
        self.client.login(username="pa", password=PW)
        self.assertEqual(self.client.get(reverse("zone_logins")).status_code, 403)
        self.assertEqual(self.post(action="toggle", user=self.sec.pk).status_code, 403)

    def test_dashboard_cards_and_alerts(self):
        r = self.client.get(reverse("zone_dashboard"))
        self.assertContains(r, "Add a church")
        self.assertContains(r, "Church logins")
        self.assertContains(r, "Campus B")
        self.assertContains(r, "has no pastor login yet")
        self.assertEqual(r.context["login_count"], 2)
