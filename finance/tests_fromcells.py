import datetime

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from cellreports.models import CellReport, ReportPartnership
from core.models import Church
from finance import services
from partnership.models import Arm
from structure.models import Cell

PW = "pass12345!"


class FromCellsTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        self.pastor = User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.client.login(username="pastor", password=PW)
        cell = Cell.objects.create(church=self.church, name="Cell A")
        arm = Arm.objects.create(name="Building", kind="local")
        report = CellReport.objects.create(church=self.church, cell=cell, date=datetime.date.today(),
                                           status="reviewed", offerings=1000, tithes=2000)
        ReportPartnership.objects.create(report=report, arm=arm, amount=500)
        self.made = services.post_cell_report(report)

    def test_page_shows_pending_then_approved(self):
        r = self.client.get(reverse("finance:from_cells"))
        self.assertContains(r, "Cell A")
        self.assertEqual((r.context["totals"]["approved"], r.context["totals"]["pending"]), (0, 3500))
        services.approve(self.pastor, next(t for t in self.made if t.category.name == "Offerings"))
        r = self.client.get(reverse("finance:from_cells"))
        self.assertEqual((r.context["totals"]["approved"], r.context["totals"]["pending"]), (1000, 2500))
        self.assertEqual(r.context["totals"]["local"], 500)

    def test_other_month_is_empty(self):
        r = self.client.get(reverse("finance:from_cells") + "?month=2001-01")
        self.assertEqual(r.context["rows"], [])

    def test_bad_month_does_not_crash(self):
        self.assertEqual(self.client.get(reverse("finance:from_cells") + "?month=junk").status_code, 200)
