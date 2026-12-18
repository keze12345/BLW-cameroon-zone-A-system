from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from finance.access import is_finance_team
from finance.models import AuditLog, FinanceSetup
from people.tests import make_person
from structure.models import Department

PW = "pass12345!"


class FinanceSetupTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.head_user = User.objects.create_user("head", password=PW, church=self.church, role=User.Role.MEMBER)
        head = make_person(self.church, "Dinga", "Head")
        head.user = self.head_user
        head.save()
        self.dept = Department.objects.create(church=self.church, name="Financial", head=head)

    def test_pastor_picks_the_finance_department(self):
        self.assertFalse(is_finance_team(self.head_user))
        self.client.login(username="pastor", password=PW)
        self.assertEqual(self.client.get(reverse("finance:setup")).status_code, 200)
        self.client.post(reverse("finance:setup"), {"department": self.dept.pk})
        self.assertEqual(FinanceSetup.objects.get(church=self.church).department, self.dept)
        self.assertTrue(is_finance_team(self.head_user))
        self.assertTrue(AuditLog.objects.filter(model="FinanceSetup", action="setup").exists())

    def test_only_the_pastor_can_change_it(self):
        FinanceSetup.objects.create(church=self.church, department=self.dept)
        self.client.login(username="head", password=PW)
        r = self.client.post(reverse("finance:setup"), {"department": self.dept.pk})
        self.assertEqual(r.status_code, 403)

    def test_another_church_department_is_refused(self):
        other = Church.objects.create(name="Church B", city="Limbe")
        foreign = Department.objects.create(church=other, name="Financial")
        self.client.login(username="pastor", password=PW)
        r = self.client.post(reverse("finance:setup"), {"department": foreign.pk})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(FinanceSetup.objects.exists())


class EmptyMemberBoxTests(TestCase):
    def test_head_with_no_members_sees_why(self):
        church = Church.objects.create(name="Church A", city="Buea")
        user = User.objects.create_user("head", password=PW, church=church, role=User.Role.MEMBER)
        person = make_person(church, "Dinga", "Head")
        person.user = user
        person.save()
        Department.objects.create(church=church, name="Financial", head=person)
        self.client.login(username="head", password=PW)
        self.assertContains(self.client.get(reverse("partnership:add")), "No members yet")
