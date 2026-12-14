import datetime

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.models import Church
from people.models import Person
from structure.models import Department

from . import services
from .models import AuditLog, Category, FinanceSetup, Transaction


class FinanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.church = Church.objects.create(name="Church A")
        cls.other = Church.objects.create(name="Church B")

        def mk(name, role, church=cls.church):
            return User.objects.create_user(name, password="x", church=church, role=role)

        cls.pastor = mk("pastor", "pastor")
        cls.head = mk("head", "unit_leader")
        cls.secretary = mk("secretary", "secretary")
        cls.outsider = mk("outsider", "member")
        cls.foreign_pastor = mk("pastorb", "pastor", cls.other)

        head_person = Person.objects.create(church=cls.church, first_name="Fin", last_name="Head", user=cls.head)
        dept = Department.objects.create(church=cls.church, name="Finance", head=head_person)
        FinanceSetup.objects.create(church=cls.church, department=dept)

        cls.tithe = Category.objects.create(church=cls.church, name="Tithe", kind="income")
        cls.rent = Category.objects.create(church=cls.church, name="Rent", kind="expense")
        cls.foreign_cat = Category.objects.create(church=cls.other, name="Tithe", kind="income")
        cls.today = timezone.localdate()

    def entry(self, user=None, **kw):
        data = dict(category=self.tithe, amount=5000, date=self.today)
        data.update(kw)
        return services.record(user or self.head, **data)

    def login(self, user):
        self.client.login(username=user.username, password="x")

    def test_who_can_open_finance(self):
        url = reverse("finance:list")
        self.assertEqual(self.client.get(url).status_code, 302)
        for user, code in ((self.pastor, 200), (self.head, 200), (self.secretary, 403), (self.outsider, 403)):
            self.login(user)
            self.assertEqual(self.client.get(url).status_code, code, user.username)

    def test_head_records_but_cannot_approve_pastor_can(self):
        t = self.entry()
        self.assertEqual(t.status, "draft")
        self.login(self.head)
        self.client.post(reverse("finance:approve", args=[t.pk]))
        t.refresh_from_db()
        self.assertEqual(t.status, "draft")  # nobody approves their own entry
        self.login(self.pastor)
        self.assertEqual(self.client.post(reverse("finance:approve", args=[t.pk])).status_code, 302)
        t.refresh_from_db()
        self.assertEqual((t.status, t.approved_by), ("approved", self.pastor))

    def test_void_needs_reason_and_row_is_kept(self):
        t = services.approve(self.pastor, self.entry())
        with self.assertRaises(ValidationError):
            services.void(self.pastor, t, "  ")
        services.void(self.pastor, t, "Entered twice")
        t.refresh_from_db()
        self.assertEqual(t.status, "voided")
        self.assertEqual(Transaction.objects.count(), 1)

    def test_closed_month_rejects_new_entries(self):
        old = datetime.date(2020, 1, 15)
        services.approve(self.pastor, self.entry(date=old))
        services.close_month(self.pastor, 2020, 1)
        with self.assertRaises(ValidationError):
            self.entry(date=datetime.date(2020, 1, 20))

    def test_cannot_close_month_with_pending_entries(self):
        self.entry(date=datetime.date(2020, 2, 10))
        with self.assertRaises(ValidationError):
            services.close_month(self.pastor, 2020, 2)

    def test_other_church_entry_is_404_not_403(self):
        t = services.record(self.foreign_pastor, category=self.foreign_cat, amount=100, date=self.today)
        self.login(self.pastor)
        self.assertEqual(self.client.post(reverse("finance:approve", args=[t.pk])).status_code, 404)

    def test_category_from_another_church_is_rejected(self):
        with self.assertRaises(ValidationError):
            services.record(self.pastor, category=self.foreign_cat, amount=100, date=self.today)

    def test_every_change_is_audited(self):
        t = self.entry()
        services.approve(self.pastor, t)
        self.assertEqual(list(AuditLog.objects.order_by("id").values_list("action", flat=True)),
                         ["create", "approve"])


class SpecialSeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.church = Church.objects.create(name="Church S")
        cls.pastor = User.objects.create_user("ps", password="x", church=cls.church, role="pastor")
        cls.seed = Category.objects.create(church=cls.church, name="Special seed", kind="income", needs_purpose=True)
        cls.tithe = Category.objects.create(church=cls.church, name="Tithe", kind="income")

    def test_special_seed_needs_a_purpose(self):
        with self.assertRaises(ValidationError):
            services.record(self.pastor, category=self.seed, amount=1000, date=timezone.localdate())
        t = services.record(self.pastor, category=self.seed, amount=1000,
                            date=timezone.localdate(), purpose="Church building")
        self.assertEqual(t.purpose, "Church building")

    def test_tithe_needs_no_purpose(self):
        t = services.record(self.pastor, category=self.tithe, amount=500, date=timezone.localdate())
        self.assertEqual(t.purpose, "")


class DepartmentApprovalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from structure.models import DepartmentMembership
        cls.church = Church.objects.create(name="Church D")
        cls.pastor = User.objects.create_user("p", password="x", church=cls.church, role="pastor")
        cls.head = User.objects.create_user("h", password="x", church=cls.church, role="unit_leader")
        cls.member = User.objects.create_user("m", password="x", church=cls.church, role="member")
        hp = Person.objects.create(church=cls.church, first_name="H", last_name="Ead", user=cls.head)
        mp = Person.objects.create(church=cls.church, first_name="M", last_name="Ember", user=cls.member)
        dept = Department.objects.create(church=cls.church, name="Finance", head=hp)
        DepartmentMembership.objects.create(department=dept, person=mp)
        FinanceSetup.objects.create(church=cls.church, department=dept)
        cls.cat = Category.objects.create(church=cls.church, name="Offering", kind="income")

    def rec(self, user):
        return services.record(user, category=self.cat, amount=100, date=timezone.localdate())

    def test_team_member_approves_heads_entry(self):
        t = services.approve(self.member, self.rec(self.head))
        self.assertEqual(t.approved_by, self.member)

    def test_cannot_approve_own_entry_even_as_pastor(self):
        with self.assertRaises(ValidationError):
            services.approve(self.head, self.rec(self.head))
        with self.assertRaises(ValidationError):
            services.approve(self.pastor, self.rec(self.pastor))

    def test_team_cannot_void_or_close(self):
        from django.core.exceptions import PermissionDenied
        t = services.approve(self.member, self.rec(self.head))
        with self.assertRaises(PermissionDenied):
            services.void(self.member, t, "mistake")
        with self.assertRaises(PermissionDenied):
            services.close_month(self.head, 2020, 1)


class CountSheetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from attendance.models import Service
        from structure.models import DepartmentMembership
        from .models import CountLine, CountSheet
        cls.CountSheet, cls.CountLine = CountSheet, CountLine
        cls.church = Church.objects.create(name="Church C")
        cls.pastor = User.objects.create_user("cp", password="x", church=cls.church, role="pastor")
        cls.head = User.objects.create_user("ch", password="x", church=cls.church, role="unit_leader")
        cls.nobody = User.objects.create_user("cn", password="x", church=cls.church, role="member")
        hp = Person.objects.create(church=cls.church, first_name="C", last_name="Head", user=cls.head)
        dept = Department.objects.create(church=cls.church, name="Finance", head=hp)
        FinanceSetup.objects.create(church=cls.church, department=dept)
        cls.tithe = Category.objects.create(church=cls.church, name="Tithe", kind="income")
        cls.seed = Category.objects.create(church=cls.church, name="Special seed", kind="income", needs_purpose=True)
        cls.service = Service.objects.create(church=cls.church, name="Sunday", date=datetime.date(2026, 5, 3))

    def sheet(self, one="Ann", two="Bob", lines=((None, 7000, ""),)):
        s = self.CountSheet.objects.create(church=self.church, service=self.service, date=self.service.date,
                                           counter_one=one, counter_two=two, created_by=self.head)
        for cat, amt, pur in lines:
            self.CountLine.objects.create(sheet=s, category=cat or self.tithe, amount=amt, purpose=pur)
        return s

    def test_posting_creates_pending_entries_linked_to_service(self):
        s = self.sheet(lines=((None, 7000, ""), (self.seed, 3000, "Building")))
        services.post_sheet(self.head, s)
        s.refresh_from_db()
        self.assertEqual(s.status, "posted")
        entries = Transaction.objects.filter(count_sheet=s)
        self.assertEqual(entries.count(), 2)
        self.assertTrue(all(t.status == "draft" and t.service == self.service for t in entries))

    def test_counters_must_be_different_people(self):
        with self.assertRaises(ValidationError):
            services.post_sheet(self.head, self.sheet(one="Ann", two=" ann "))
        self.assertEqual(Transaction.objects.count(), 0)

    def test_cannot_post_twice_or_empty(self):
        s = self.sheet()
        services.post_sheet(self.head, s)
        with self.assertRaises(ValidationError):
            services.post_sheet(self.head, s)
        with self.assertRaises(ValidationError):
            services.post_sheet(self.head, self.sheet(lines=()))

    def test_closed_month_posts_nothing(self):
        services.close_month(self.pastor, 2026, 5)
        s = self.sheet()
        with self.assertRaises(ValidationError):
            services.post_sheet(self.head, s)
        self.assertEqual(Transaction.objects.count(), 0)
        s.refresh_from_db()
        self.assertEqual(s.status, "draft")

    def test_poster_cannot_approve_but_pastor_can(self):
        services.post_sheet(self.head, self.sheet())
        t = Transaction.objects.get()
        with self.assertRaises(ValidationError):
            services.approve(self.head, t)
        self.assertEqual(services.approve(self.pastor, t).status, "approved")

    def test_outsider_blocked_and_other_church_is_404(self):
        s = self.sheet()
        self.client.login(username="cn", password="x")
        self.assertEqual(self.client.get(reverse("finance:counts")).status_code, 403)
        other = Church.objects.create(name="Other")
        stranger = User.objects.create_user("so", password="x", church=other, role="pastor")
        self.client.login(username="so", password="x")
        self.assertEqual(self.client.get(reverse("finance:count_edit", args=[s.pk])).status_code, 404)

    def test_form_requires_purpose_for_seed_and_saves_lines(self):
        self.client.login(username="ch", password="x")
        url = reverse("finance:count_new")
        base = {"date": "2026-05-03", "counter_one": "Ann", "counter_two": "Bob", "method": "cash",
                f"amt_{self.tithe.pk}_0": "5000", f"amt_{self.seed.pk}_0": "2000"}
        self.client.post(url, base)
        self.assertEqual(self.CountSheet.objects.count(), 0)  # seed without purpose rejected
        base[f"pur_{self.seed.pk}_0"] = "Crusade"
        self.client.post(url, base)
        s = self.CountSheet.objects.get()
        self.assertEqual(s.total, 7000)
