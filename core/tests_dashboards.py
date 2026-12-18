from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from finance.models import FinanceSetup
from people.tests import make_person
from structure.models import Department

PW = "Strong#Pass2026"


class RoleDashboardTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password=PW, church=self.church, role="pastor")
        User.objects.create_user("plain", password=PW, church=self.church, role="member")
        self.head = self.make_head("head", "Choir")
        fin = self.make_head("fin", "Financial")
        FinanceSetup.objects.create(church=self.church, department=Department.objects.get(name="Financial"))

    def make_head(self, username, dept):
        user = User.objects.create_user(username, password=PW, church=self.church, role="member")
        person = make_person(self.church, username.title(), "Lead")
        person.user = user
        person.save()
        Department.objects.create(church=self.church, name=dept, head=person)
        return user

    def home(self, username):
        self.client.login(username=username, password=PW)
        r = self.client.get(reverse("home"))
        self.assertEqual(r.status_code, 200)
        return r

    def test_pastor_gets_the_full_quick_actions(self):
        r = self.home("pastor")
        for text in ("Quick actions", "Add first-timer", "Add person", "Import members", "Record money"):
            self.assertContains(r, text)

    def test_department_head_sees_only_their_scope(self):
        r = self.home("head")
        self.assertContains(r, "My members")
        self.assertContains(r, "Record partnership")
        for text in ("Add first-timer", "Import members", "Awards", "Record money"):
            self.assertNotContains(r, text)

    def test_finance_team_gets_money_cards(self):
        r = self.home("fin")
        self.assertContains(r, "Waiting for approval")
        self.assertContains(r, "Approved this month")
        self.assertContains(r, "Record money")
        self.assertNotContains(r, "Import members")

    def test_a_plain_member_gets_the_simple_page(self):
        r = self.home("plain")
        self.assertContains(r, "Your profile")
        self.assertNotContains(r, "Quick actions")
