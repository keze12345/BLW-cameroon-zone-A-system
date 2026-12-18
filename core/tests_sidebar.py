from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from finance.models import FinanceSetup
from people.tests import make_person
from structure.models import Department

PW = "Strong#Pass2026"


class SidebarScopeTests(TestCase):
    def setUp(self):
        self.zone = Church.objects.create(name="Zone A", level="zone")
        self.church = Church.objects.create(name="Campus A", parent=self.zone)
        User.objects.create_user("pastor", password=PW, church=self.church, role="pastor")
        User.objects.create_user("zonal", password=PW, church=self.zone, role="overseer")
        self.head = self.make_head("head", "Choir")
        self.fin = self.make_head("fin", "Financial")
        FinanceSetup.objects.create(church=self.church, department=Department.objects.get(name="Financial"))

    def make_head(self, username, dept):
        user = User.objects.create_user(username, password=PW, church=self.church, role="member")
        person = make_person(self.church, username.title(), "Lead")
        person.user = user
        person.save()
        Department.objects.create(church=self.church, name=dept, head=person)
        return user

    def page(self, username, name, *args):
        self.client.login(username=username, password=PW)
        r = self.client.get(reverse(name, args=args))
        self.assertEqual(r.status_code, 200)
        return r

    def test_pastor_sees_every_finance_page_including_setup_and_audit(self):
        r = self.page("pastor", "finance:list")
        for name in ("finance:counts", "finance:summary", "finance:categories", "finance:from_cells",
                     "finance:audit", "finance:setup"):
            self.assertContains(r, f'href="{reverse(name)}"')

    def test_finance_head_does_not_get_pastor_only_pages(self):
        r = self.page("fin", "finance:list")
        self.assertContains(r, f'href="{reverse("finance:counts")}"')
        self.assertContains(r, f'href="{reverse("finance:summary")}"')
        self.assertNotContains(r, f'href="{reverse("finance:setup")}"')
        self.assertNotContains(r, f'href="{reverse("finance:audit")}"')

    def test_structure_pages_for_the_pastor_only(self):
        r = self.page("pastor", "structure:overview")
        self.assertContains(r, f'href="{reverse("structure:senior_cells")}"')
        self.assertContains(r, "Department heads")
        r = self.page("head", "home")
        self.assertNotContains(r, reverse("structure:overview"))

    def test_department_head_gets_partnership_but_not_arms(self):
        r = self.page("head", "partnership:summary")
        self.assertContains(r, f'href="{reverse("partnership:add")}"')
        self.assertNotContains(r, f'href="{reverse("partnership:arms")}"')
        r = self.page("pastor", "partnership:summary")
        self.assertContains(r, f'href="{reverse("partnership:arms")}"')

    def test_overseer_sees_the_zone_menu_only(self):
        self.client.login(username="zonal", password=PW)
        r = self.client.get(reverse("zone_dashboard"))
        for name in ("zone_dashboard", "zone_churches", "zone_logins"):
            self.assertContains(r, f'href="{reverse(name)}"')
        self.assertNotContains(r, f'href="{reverse("people:list")}"')
        self.assertNotContains(r, f'href="{reverse("finance:list")}"')

    def test_pastor_does_not_see_the_zone_menu(self):
        r = self.page("pastor", "home")
        self.assertNotContains(r, reverse("zone_logins"))
