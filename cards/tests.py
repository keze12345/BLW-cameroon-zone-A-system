from django.test import TestCase

from accounts.models import User
from attendance.models import Badge, Service
from core.models import Church
from people.tests import make_person


class CardAndDashboardTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password="pw12345!", church=self.church, role=User.Role.PASTOR)
        User.objects.create_user("plain", password="pw12345!", church=self.church, role=User.Role.MEMBER)
        self.grace = make_person(self.church, status="member")
        self.service = Service.objects.create(church=self.church)

    def test_staff_pages_print_and_reissue(self):
        self.client.login(username="pastor", password="pw12345!")
        for url in ["/cards/", f"/attendance/{self.service.pk}/report/"]:
            self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post("/cards/print/", {"person": [self.grace.pk]})
        self.assertContains(response, "data:image/svg+xml;base64,")
        old = Badge.objects.get().token
        self.client.post(f"/cards/{self.grace.pk}/reissue/")
        self.assertNotEqual(Badge.objects.get().token, old)

    def test_plain_member_is_refused(self):
        self.client.login(username="plain", password="pw12345!")
        for url in ["/cards/"]:
            self.assertEqual(self.client.get(url).status_code, 403)
