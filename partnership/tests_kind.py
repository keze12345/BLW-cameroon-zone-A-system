from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.models import Church
from partnership.models import Arm, Partnership
from people.tests import make_person

PW = "pass12345!"


class ArmKindTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.client.login(username="pastor", password=PW)
        self.person = make_person(self.church, "Ada", "Obi")

    def test_arms_default_to_ministry(self):
        self.assertEqual(Arm.objects.create(name="Healing Streams").kind, "ministry")

    def test_pastor_can_add_a_local_arm(self):
        self.client.post(reverse("partnership:arms"), {"name": "Church building", "kind": "local", "is_active": "on"})
        self.assertEqual(Arm.objects.get(name="Church building").kind, "local")

    def test_dashboard_splits_local_and_ministry(self):
        local = Arm.objects.create(name="Church building", kind="local")
        mini = Arm.objects.create(name="Healing Streams", kind="ministry")
        today = timezone.localdate()
        Partnership.objects.create(church=self.church, arm=local, person=self.person, amount=3000, date=today)
        Partnership.objects.create(church=self.church, arm=mini, person=self.person, amount=5000, date=today)
        r = self.client.get(reverse("partnership:summary"))
        self.assertEqual((r.context["local"], r.context["ministry"]), (3000, 5000))
