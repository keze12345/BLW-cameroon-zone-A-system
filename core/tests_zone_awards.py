import datetime

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from partnership.models import Arm, Partnership
from people.tests import make_person

PW = "Strong#Pass2026"


class ZoneAwardsTests(TestCase):
    def setUp(self):
        self.zone = Church.objects.create(name="Zone A", level="zone")
        self.a = Church.objects.create(name="Campus A", parent=self.zone)
        self.b = Church.objects.create(name="Campus B", parent=self.zone)
        other = Church.objects.create(name="Zone Z", level="zone")
        self.foreign = Church.objects.create(name="Foreign", parent=other)
        User.objects.create_user("zonal", password=PW, church=self.zone, role="overseer")
        User.objects.create_user("pa", password=PW, church=self.a, role="pastor")
        arm = Arm.objects.create(name="Healing School")
        d = datetime.date(2026, 3, 5)
        for church, amt in ((self.a, 5000), (self.b, 9000), (self.foreign, 99999)):
            Partnership.objects.create(church=church, arm=arm, person=make_person(church, "P", "X"),
                                       amount=amt, date=d)

    def test_campuses_ranked_and_foreign_zone_excluded(self):
        self.client.login(username="zonal", password=PW)
        r = self.client.get(reverse("zone_awards"), {"year": 2026, "month": 3})
        self.assertEqual(r.status_code, 200)
        rows = r.context["cards"][0]["tables"][0]["rows"]
        self.assertEqual(rows, [("Campus B", 9000), ("Campus A", 5000)])

    def test_church_pastor_cannot_open_zone_awards(self):
        self.client.login(username="pa", password=PW)
        self.assertEqual(self.client.get(reverse("zone_awards")).status_code, 403)

    def test_zone_sees_finance_summary_but_not_entries_or_audit_while_viewing(self):
        self.client.login(username="zonal", password=PW)
        self.client.post(reverse("zone_view_church", args=[self.a.pk]))
        self.assertEqual(self.client.get(reverse("finance:list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("finance:audit")).status_code, 403)
        self.assertEqual(self.client.get(reverse("finance:export")).status_code, 403)
        self.assertEqual(self.client.get(reverse("finance:summary")).status_code, 200)
