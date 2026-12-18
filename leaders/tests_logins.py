from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from people.tests import make_person
from structure.models import Cell

PW = "pass12345!"


class LoginToggleTests(TestCase):
    def setUp(self):
        church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("boss", password=PW, church=church, role=User.Role.PASTOR, is_superuser=True)
        self.person = make_person(church, "Mary", "Leader")
        self.leader = User.objects.create_user("mary", password=PW, church=church, role=User.Role.MEMBER)
        self.person.user = self.leader
        self.person.save()
        Cell.objects.create(church=church, name="Cell A", leader=self.person)

    def toggle(self):
        self.client.login(username="boss", password=PW)
        return self.client.post(reverse("leaders:logins"), {"person": self.person.pk, "action": "toggle"})

    def test_disable_blocks_sign_in_and_enable_restores_it(self):
        self.toggle()
        self.leader.refresh_from_db()
        self.assertFalse(self.leader.is_active)
        self.assertFalse(self.client.login(username="mary", password=PW))
        self.toggle()
        self.leader.refresh_from_db()
        self.assertTrue(self.leader.is_active)
        self.assertTrue(self.client.login(username="mary", password=PW))

    def test_page_shows_the_switch(self):
        self.client.login(username="boss", password=PW)
        self.assertContains(self.client.get(reverse("leaders:logins")), "Disable login")
