import datetime

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from finance.models import Category, Transaction
from partnership.models import Arm

PW = "pass12345!"


class FinanceBase(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.client.login(username="pastor", password=PW)
        self.tithes = Category.objects.create(church=self.church, name="Tithes", kind="income")
        self.partner = Category.objects.create(church=self.church, name="Partnership", kind="income",
                                               is_partnership=True)
        self.local = Arm.objects.create(name="Building fund", kind="local")
        self.ministry = Arm.objects.create(name="Rhapsody", kind="ministry")

    def entry(self, **kw):
        base = {"category": self.partner.pk, "amount": 5000, "method": "cash",
                "date": datetime.date.today().isoformat()}
        return self.client.post(reverse("finance:add"), {**base, **kw})


class CategoryTabTests(FinanceBase):
    def test_page_opens_and_adds_a_category(self):
        self.assertEqual(self.client.get(reverse("finance:categories")).status_code, 200)
        self.client.post(reverse("finance:categories"),
                         {"action": "add", "name": "Building fund", "kind": "income", "is_partnership": "on"})
        c = Category.objects.get(church=self.church, name="Building fund")
        self.assertTrue(c.is_partnership)

    def test_duplicate_name_is_refused(self):
        self.client.post(reverse("finance:categories"), {"action": "add", "name": "tithes", "kind": "income"})
        self.assertEqual(Category.objects.filter(church=self.church, name__iexact="tithes").count(), 1)

    def test_archive_and_delete_rules(self):
        url = reverse("finance:categories")
        self.client.post(url, {"action": "toggle", "category": self.tithes.pk})
        self.tithes.refresh_from_db()
        self.assertFalse(self.tithes.is_active)
        Transaction.objects.create(church=self.church, category=self.partner, amount=100, arm=self.local)
        self.client.post(url, {"action": "delete", "category": self.partner.pk})
        self.assertTrue(Category.objects.filter(pk=self.partner.pk).exists())
        self.client.post(url, {"action": "delete", "category": self.tithes.pk})
        self.assertFalse(Category.objects.filter(pk=self.tithes.pk).exists())


class ArmOnEntryTests(FinanceBase):
    def test_partnership_entry_needs_an_arm(self):
        self.assertEqual(self.entry().status_code, 200)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_partnership_entry_keeps_its_arm(self):
        from people.tests import make_person
        giver = make_person(self.church, "Ada", "Giver")
        self.entry(arm=self.local.pk, person=giver.pk)
        t = Transaction.objects.get()
        self.assertEqual((t.arm, t.person), (self.local, giver))

    def test_partnership_entry_needs_a_giver(self):
        self.entry(arm=self.local.pk)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_other_categories_ignore_the_arm(self):
        self.entry(category=self.tithes.pk, arm=self.local.pk)
        self.assertIsNone(Transaction.objects.get().arm)


class LocalMinistrySplitTests(FinanceBase):
    def setUp(self):
        super().setUp()
        Transaction.objects.create(church=self.church, category=self.partner, amount=11111, arm=self.local,
                                   status="approved", reference="REF-LOCAL")
        Transaction.objects.create(church=self.church, category=self.partner, amount=22222, arm=self.ministry,
                                   status="approved", reference="REF-MIN")

    def test_list_filters_by_local_or_ministry(self):
        local = self.client.get(reverse("finance:list") + "?scope=local")
        self.assertContains(local, "REF-LOCAL")
        self.assertNotContains(local, "REF-MIN")
        ministry = self.client.get(reverse("finance:list") + "?scope=ministry")
        self.assertContains(ministry, "REF-MIN")
        self.assertNotContains(ministry, "REF-LOCAL")

    def test_summary_shows_both_totals(self):
        r = self.client.get(reverse("finance:summary"))
        self.assertContains(r, "Local partnership total")
        self.assertEqual((r.context["local_total"], r.context["ministry_total"]), (11111, 22222))

    def test_csv_has_the_new_columns(self):
        r = self.client.get(reverse("finance:export"))
        self.assertContains(r, "Local or ministry")
