from django.test import TestCase

from accounts.models import User
from core.models import Church
from people.tests import make_person
from structure.models import Cell, CellMembership

from .models import Message, Recipient

PASSWORD = "pw12345!"


class MessagingTests(TestCase):
    def setUp(self):
        church = Church.objects.create(name="Church A", city="Buea")
        head = User.objects.create_user("head", password=PASSWORD, church=church, role=User.Role.MEMBER)
        User.objects.create_user("plain", password=PASSWORD, church=church, role=User.Role.MEMBER)
        leader = make_person(church, "Paul", "Ndifor", user=head)
        self.cell = Cell.objects.create(church=church, name="Faith", leader=leader)
        self.other = Cell.objects.create(church=church, name="Hope")
        grace = make_person(church, phone="677123456")
        CellMembership.objects.create(cell=self.cell, person=grace)
        make_person(church, "Not", "Mine", phone="677000000")

    def compose(self, audience):
        return self.client.post("/messages/new/", {
            "title": "Service", "audience": audience, "body": "Hello {first_name}"})

    def test_head_messages_only_own_members(self):
        self.client.login(username="head", password=PASSWORD)
        self.compose("all")
        r = Recipient.objects.get()
        self.assertEqual((r.phone, r.text), ("237677123456", "Hello Grace"))
        self.assertEqual(self.client.get(f"/messages/{r.message_id}/").status_code, 200)
        response = self.client.post(f"/messages/send/{r.pk}/", {"text": "Hi Grace"})
        self.assertEqual(response["Location"], "https://wa.me/237677123456?text=Hi%20Grace")

    def test_head_cannot_message_another_cell(self):
        self.client.login(username="head", password=PASSWORD)
        self.compose(f"cell:{self.other.pk}")
        self.assertEqual(Message.objects.count(), 0)

    def test_plain_member_is_refused(self):
        self.client.login(username="plain", password=PASSWORD)
        self.assertEqual(self.client.get("/messages/").status_code, 403)
