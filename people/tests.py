import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import User
from core.models import Church

from .models import Person, intl_digits

PASSWORD = "pw12345!"


def make_person(church, first="Grace", last="Mensah", **extra):
    return Person.objects.create(church=church, first_name=first, last_name=last, **extra)


class PeopleTestCase(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        self.other = Church.objects.create(name="Church B", city="Douala")
        self.pastor = User.objects.create_user(
            "pastor", password=PASSWORD, church=self.church, role=User.Role.PASTOR)
        User.objects.create_user(
            "member", password=PASSWORD, church=self.church, role=User.Role.MEMBER)
        self.client.login(username="pastor", password=PASSWORD)

    def full_data(self, **overrides):
        data = {
            "first_name": "Daniel", "last_name": "Fon", "gender": "male",
            "date_of_birth": "1995-04-12", "marital_status": "single",
            "occupation": "Engineer", "phone": "677000111", "whatsapp": "",
            "email": "daniel@example.com", "address": "Molyko",
            "status": "member", "joined_on": "2026-01-04", "source": "invited",
            "invited_by": "Grace", "notes": "Plays keyboard",
        }
        data.update(overrides)
        return data


class AccessTests(PeopleTestCase):
    def test_login_required(self):
        self.client.logout()
        response = self.client.get(reverse("people:list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_member_role_is_forbidden(self):
        self.client.logout()
        self.client.login(username="member", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("people:list")).status_code, 403)


class CreateEditTests(PeopleTestCase):
    def test_quick_add_creates_first_timer(self):
        response = self.client.post(reverse("people:first_timer"), {
            "first_name": "ama", "last_name": "tabi", "phone": "677123456",
            "gender": "female", "source": "walk_in",
        })
        person = Person.objects.get(phone="677123456")
        self.assertRedirects(response, person.get_absolute_url())
        self.assertEqual(person.first_name, "Ama")
        self.assertEqual(person.status, Person.Status.FIRST_TIMER)
        self.assertEqual(person.church, self.church)
        self.assertEqual(person.created_by, self.pastor)

    def test_save_and_add_another(self):
        response = self.client.post(reverse("people:first_timer"), {
            "first_name": "Ama", "last_name": "Tabi", "next": "again",
        })
        self.assertRedirects(response, reverse("people:first_timer"))
        self.assertEqual(Person.objects.count(), 1)

    def test_duplicate_is_rejected(self):
        make_person(self.church, "Ama", "Tabi", phone="677123456")
        response = self.client.post(reverse("people:first_timer"), {
            "first_name": "Ama", "last_name": "Tabi", "phone": "+237 677 123 456",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already registered")
        self.assertEqual(Person.objects.filter(first_name="Ama").count(), 1)

    def test_add_person_with_all_details(self):
        response = self.client.post(reverse("people:add"), self.full_data())
        self.assertEqual(response.status_code, 302)
        person = Person.objects.get(first_name="Daniel")
        self.assertEqual(person.status, "member")
        self.assertEqual(person.occupation, "Engineer")
        self.assertEqual(person.church, self.church)

    def test_edit_person(self):
        person = make_person(self.church)
        data = self.full_data(first_name="Grace", last_name="Mensah", occupation="Nurse")
        response = self.client.post(reverse("people:edit", args=[person.pk]), data)
        self.assertEqual(response.status_code, 302)
        person.refresh_from_db()
        self.assertEqual(person.occupation, "Nurse")

    def test_photo_is_resized(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        with override_settings(MEDIA_ROOT=tmp):
            buffer = BytesIO()
            Image.new("RGB", (2000, 1500), (200, 30, 30)).save(buffer, "PNG")
            upload = SimpleUploadedFile("big.png", buffer.getvalue(), content_type="image/png")
            response = self.client.post(
                reverse("people:add"), self.full_data(first_name="Pic", photo=upload))
            self.assertEqual(response.status_code, 302)
            person = Person.objects.get(first_name="Pic")
            self.assertTrue(person.photo.name.endswith(".jpg"))
            with Image.open(person.photo.path) as image:
                self.assertLessEqual(max(image.size), 800)


class ListTests(PeopleTestCase):
    def test_search_by_name_and_phone(self):
        make_person(self.church, "Grace", "Mensah", phone="677111111")
        make_person(self.church, "Paul", "Ndifor", phone="699222222")
        url = reverse("people:list")
        response = self.client.get(url, {"q": "grace"})
        self.assertContains(response, "Grace Mensah")
        self.assertNotContains(response, "Paul Ndifor")
        self.assertContains(self.client.get(url, {"q": "grace mensah"}), "Grace Mensah")
        self.assertContains(self.client.get(url, {"q": "699222"}), "Paul Ndifor")

    def test_status_filter_and_inactive_hidden(self):
        make_person(self.church, "Active", "One", status="member")
        make_person(self.church, "Gone", "Two", status="inactive")
        url = reverse("people:list")
        response = self.client.get(url)
        self.assertContains(response, "Active One")
        self.assertNotContains(response, "Gone Two")
        self.assertContains(self.client.get(url, {"status": "inactive"}), "Gone Two")

    def test_other_church_is_invisible(self):
        outsider = make_person(self.other, "Secret", "Person")
        self.assertEqual(self.client.get(reverse("people:detail", args=[outsider.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("people:edit", args=[outsider.pk])).status_code, 404)
        response = self.client.post(reverse("people:status", args=[outsider.pk]), {"status": "member"})
        self.assertEqual(response.status_code, 404)
        outsider.refresh_from_db()
        self.assertEqual(outsider.status, Person.Status.FIRST_TIMER)
        self.assertNotContains(self.client.get(reverse("people:list")), "Secret Person")


class StatusTests(PeopleTestCase):
    def test_status_advance(self):
        person = make_person(self.church)
        response = self.client.post(reverse("people:status", args=[person.pk]), {"status": "new_convert"})
        self.assertEqual(response.status_code, 302)
        person.refresh_from_db()
        self.assertEqual(person.status, "new_convert")

    def test_invalid_status_rejected_and_get_not_allowed(self):
        person = make_person(self.church)
        url = reverse("people:status", args=[person.pk])
        self.client.post(url, {"status": "bogus"})
        person.refresh_from_db()
        self.assertEqual(person.status, Person.Status.FIRST_TIMER)
        self.assertEqual(self.client.get(url).status_code, 405)


class ModelTests(TestCase):
    def test_phone_normalisation(self):
        self.assertEqual(intl_digits("677 123 456"), "237677123456")
        self.assertEqual(intl_digits("+237 677 123 456"), "237677123456")
        self.assertEqual(intl_digits("0677123456"), "237677123456")
        self.assertEqual(intl_digits("237677123456"), "237677123456")
        self.assertEqual(intl_digits("+44 7700 900123"), "447700900123")
        self.assertEqual(intl_digits(""), "")
        person = Person(phone="677 123 456")
        self.assertEqual(person.whatsapp_link, "https://wa.me/237677123456")
        self.assertEqual(person.tel_link, "tel:+237677123456")
        person = Person(phone="677 123 456", whatsapp="699 000 111")
        self.assertEqual(person.whatsapp_link, "https://wa.me/237699000111")
        self.assertEqual(Person().whatsapp_link, "")

    def test_journey_and_next_status(self):
        member = Person(status="member")
        self.assertEqual([s["state"] for s in member.journey], ["done", "done", "current", "todo"])
        self.assertEqual(member.next_status, "worker")
        self.assertIsNone(Person(status="worker").next_status)
        inactive = Person(status="inactive")
        self.assertIsNone(inactive.next_status)
        self.assertEqual([s["state"] for s in inactive.journey], ["todo"] * 4)
        self.assertEqual(Person(first_name="Ama", last_name="Tabi").initials, "AT")


class DashboardTests(PeopleTestCase):
    def test_dashboard_stats(self):
        make_person(self.church, "A", "One", status="member")
        make_person(self.church, "B", "Two", status="first_timer")
        make_person(self.church, "C", "Three", status="inactive")
        make_person(self.other, "D", "Four")
        response = self.client.get(reverse("home"))
        values = {s["label"]: s["value"] for s in response.context["stats"]}
        self.assertEqual(values["People"], 2)
        self.assertEqual(values["First-timers"], 1)
        self.assertEqual(values["Members"], 1)
        self.assertContains(response, "Recently added")
        self.assertNotContains(response, "D Four")
