from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from core.models import Church
from people.models import Person


class PrivateMediaTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Media Test Church", city="Buea")
        self.user = User.objects.create_user(
            username="media-secretary",
            password="testpass123",
            church=self.church,
            role=User.Role.SECRETARY,
        )
        self.person = Person.objects.create(
            church=self.church,
            first_name="Test",
            last_name="Member",
            photo="people/photos/2026/member.png",
        )
        self.media_dir = TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_file = Path(self.media_dir.name) / self.person.photo.name
        media_file.parent.mkdir(parents=True)
        media_file.write_bytes(b"test image")

    def test_staff_can_access_a_photo_in_their_church(self):
        with override_settings(MEDIA_ROOT=self.media_dir.name):
            self.client.login(username="media-secretary", password="testpass123")
            response = self.client.get(self.person.photo.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"test image")

    def test_photo_requires_login(self):
        response = self.client.get(self.person.photo.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_staff_cannot_access_another_church_photo(self):
        other_church = Church.objects.create(name="Other Media Church", city="Douala")
        Person.objects.create(
            church=other_church,
            first_name="Other",
            last_name="Member",
            photo="people/photos/2026/other.png",
        )
        self.client.login(username="media-secretary", password="testpass123")
        response = self.client.get("/media/people/photos/2026/other.png")
        self.assertEqual(response.status_code, 404)

    def test_finance_receipts_require_finance_access(self):
        self.client.login(username="media-secretary", password="testpass123")
        response = self.client.get("/media/receipts/2026/12/receipt.png")
        self.assertEqual(response.status_code, 403)

    def test_unknown_media_paths_are_not_served(self):
        self.client.login(username="media-secretary", password="testpass123")
        response = self.client.get("/media/private/secret.txt")
        self.assertEqual(response.status_code, 404)
