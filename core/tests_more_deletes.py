import datetime

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from cellreports.models import CellReport
from core.models import Church
from finance import services
from finance.models import Category, Transaction
from partnership.models import Arm, Partnership
from structure.models import Cell

PW = "pass12345!"


class MoreDeleteTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        User.objects.create_user("member", password=PW, church=self.church, role=User.Role.MEMBER)
        self.cell = Cell.objects.create(church=self.church, name="Cell A")
        self.arm = Arm.objects.create(name="Building", kind="local")

    def delete(self, key, pk, user="pastor"):
        self.client.login(username=user, password=PW)
        return self.client.post(reverse("confirm_delete", args=[key, pk]), {"action": "delete", "confirm": "on"})

    def record(self):
        return Partnership.objects.create(church=self.church, arm=self.arm, cell=self.cell, amount=100)

    def test_partnership_record_is_deleted_after_confirming(self):
        p = self.record()
        self.delete("partnership", p.pk)
        self.assertFalse(Partnership.objects.filter(pk=p.pk).exists())

    def test_partnership_record_from_finance_cannot_be_deleted(self):
        p = self.record()
        cat = Category.objects.create(church=self.church, name="Partnership", kind="income", is_partnership=True)
        Transaction.objects.create(church=self.church, category=cat, amount=100, arm=self.arm,
                                   cell=self.cell, partnership=p)
        self.delete("partnership", p.pk)
        self.assertTrue(Partnership.objects.filter(pk=p.pk).exists())

    def test_members_cannot_delete(self):
        p = self.record()
        r = self.delete("partnership", p.pk, user="member")
        self.assertNotEqual(r.status_code, 200)
        self.assertTrue(Partnership.objects.filter(pk=p.pk).exists())

    def test_unused_arm_is_deleted_but_used_arm_is_kept(self):
        spare = Arm.objects.create(name="Spare", kind="ministry")
        self.delete("arm", spare.pk)
        self.assertFalse(Arm.objects.filter(pk=spare.pk).exists())
        self.record()
        self.delete("arm", self.arm.pk)
        self.assertTrue(Arm.objects.filter(pk=self.arm.pk).exists())

    def test_cell_report_with_live_finance_entries_is_protected(self):
        report = CellReport.objects.create(church=self.church, cell=self.cell, date=datetime.date.today(),
                                           status="reviewed", offerings=1000)
        services.post_cell_report(report)
        self.delete("cell-report", report.pk)
        self.assertTrue(CellReport.objects.filter(pk=report.pk).exists())
        services.withdraw_cell_report(report)
        self.delete("cell-report", report.pk)
        self.assertFalse(CellReport.objects.filter(pk=report.pk).exists())


class MessageDeleteTests(TestCase):
    def test_deleting_a_message_removes_its_queue(self):
        from messaging.models import Message
        church = Church.objects.create(name="Church B", city="Buea")
        pastor = User.objects.create_user("pastorb", password=PW, church=church, role=User.Role.PASTOR)
        m = Message.objects.create(church=church, sender=pastor, title="Hello", audience="All", body="Hi")
        self.client.login(username="pastorb", password=PW)
        self.client.post(reverse("confirm_delete", args=["message", m.pk]), {"action": "delete", "confirm": "on"})
        self.assertFalse(Message.objects.filter(pk=m.pk).exists())
