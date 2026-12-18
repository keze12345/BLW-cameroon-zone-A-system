import datetime

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from cellreports.models import CellReport, ReportPartnership
from core.models import Church
from finance import services
from finance.models import Category, Transaction
from partnership.models import Arm, Partnership
from structure.models import Cell

PW = "pass12345!"


class CellMoneyTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        self.pastor = User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.cell = Cell.objects.create(church=self.church, name="Cell A")
        self.local = Arm.objects.create(name="Building", kind="local")
        self.ministry = Arm.objects.create(name="Rhapsody", kind="ministry")
        self.report = CellReport.objects.create(
            church=self.church, cell=self.cell, date=datetime.date.today(), status="reviewed",
            offerings=1000, tithes=2000, thanksgiving=300, seed=400, first_fruit=500)
        ReportPartnership.objects.create(report=self.report, arm=self.local, amount=700)
        ReportPartnership.objects.create(report=self.report, arm=self.ministry, amount=800)

    def live(self):
        return Transaction.objects.exclude(status="voided")

    def test_approved_report_becomes_draft_entries(self):
        made = services.post_cell_report(self.report)
        self.assertEqual(len(made), 7)
        self.assertEqual(sum(t.amount for t in made), 5700)
        for t in made:
            self.assertEqual((t.status, t.cell, t.cell_report, t.recorded_by), ("draft", self.cell, self.report, None))
        seed = next(t for t in made if t.category.needs_purpose)
        self.assertIn("Cell A", seed.purpose)
        arms = {t.arm.kind for t in made if t.category.is_partnership}
        self.assertEqual(arms, {"local", "ministry"})
        self.assertEqual(Partnership.objects.count(), 0)  # made only when Finance approves

    def test_posting_twice_does_not_double_count(self):
        services.post_cell_report(self.report)
        self.assertEqual(services.post_cell_report(self.report), [])
        self.assertEqual(self.live().count(), 7)

    def test_zero_amounts_are_skipped(self):
        CellReport.objects.filter(pk=self.report.pk).update(offerings=0, thanksgiving=0, seed=0, first_fruit=0)
        self.report.refresh_from_db()
        self.report.partnerships.all().delete()
        self.assertEqual(len(services.post_cell_report(self.report)), 1)

    def test_withdraw_voids_drafts_and_allows_reposting(self):
        services.post_cell_report(self.report)
        services.withdraw_cell_report(self.report)
        self.assertEqual(self.live().count(), 0)
        self.assertEqual(Partnership.objects.count(), 0)
        self.assertEqual(len(services.post_cell_report(self.report)), 7)

    def test_withdraw_is_blocked_after_finance_approves(self):
        made = services.post_cell_report(self.report)
        services.approve(self.pastor, made[0])
        with self.assertRaises(ValidationError):
            services.withdraw_cell_report(self.report)
        self.assertEqual(self.live().count(), 7)

    def test_pastor_can_approve_and_pages_show_it(self):
        made = services.post_cell_report(self.report)
        local = next(t for t in made if t.arm and t.arm.kind == "local")
        services.approve(self.pastor, local)
        self.assertEqual(Partnership.objects.filter(cell=self.cell, arm=self.local).count(), 1)
        self.client.login(username="pastor", password=PW)
        self.assertEqual(self.client.get(reverse("finance:list")).status_code, 200)
        r = self.client.get(reverse("finance:summary"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.context["local_total"], r.context["ministry_total"]), (700, 0))
