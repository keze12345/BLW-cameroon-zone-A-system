from django.test import TestCase

from accounts.models import User
from core.models import Church
from people.tests import make_person

from .models import Batch, Enrolment


class FoundationTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password="pw12345!", church=self.church, role=User.Role.PASTOR)
        self.client.login(username="pastor", password="pw12345!")
        self.batch = Batch.objects.create(church=self.church, name="January Class")
        self.grace = make_person(self.church)

    def save(self, classes):
        e = Enrolment.objects.get()
        self.client.post(self.batch.get_absolute_url(), {
            "action": "save", f"classes_{e.pk}": classes, f"status_{e.pk}": "graduated"})
        e.refresh_from_db()
        return e

    def test_enrol_then_graduate_only_when_complete(self):
        self.client.post(self.batch.get_absolute_url(), {"action": "enrol", "people": [self.grace.pk]})
        self.assertEqual(self.save(3).status, "ongoing")
        done = self.save(7)
        self.assertEqual(done.status, "graduated")
        self.assertIsNotNone(done.graduated_on)

    def test_other_church_batch_is_hidden(self):
        other = Church.objects.create(name="Church B", city="Douala")
        batch = Batch.objects.create(church=other, name="Theirs")
        self.assertEqual(self.client.get(batch.get_absolute_url()).status_code, 404)

    def test_pages_load(self):
        for url in ["/foundation/", "/foundation/new/", self.batch.get_absolute_url()]:
            self.assertEqual(self.client.get(url).status_code, 200)


import datetime as _dt  # noqa: E402

from django.urls import reverse as _reverse  # noqa: E402

from accounts.models import User as _User  # noqa: E402
from core.models import Church as _Church  # noqa: E402
from people.models import Person as _Person  # noqa: E402

from .models import Batch as _Batch, ClassAttendance as _CA, Enrolment as _Enrolment  # noqa: E402
from .register import ensure_sessions as _ensure  # noqa: E402


class ClassRegisterTests(TestCase):
    def setUp(self):
        self.church = _Church.objects.create(name="FS Church")
        self.pastor = _User.objects.create_user("fsp", password="x", church=self.church, role="pastor")
        self.batch = _Batch.objects.create(church=self.church, name="Batch 1", total_classes=3)
        self.ann = _Person.objects.create(church=self.church, first_name="Ann", last_name="A")
        self.bob = _Person.objects.create(church=self.church, first_name="Bob", last_name="B")
        self.ea = _Enrolment.objects.create(batch=self.batch, person=self.ann, classes_attended=2)
        self.eb = _Enrolment.objects.create(batch=self.batch, person=self.bob)
        self.client.login(username="fsp", password="x")

    def test_old_counts_are_converted_to_ticks_once(self):
        sessions = _ensure(self.batch)
        self.assertEqual(len(sessions), 3)
        self.assertEqual(_CA.objects.filter(enrolment=self.ea).count(), 2)
        _ensure(self.batch)
        self.assertEqual(_CA.objects.filter(enrolment=self.ea).count(), 2)

    def post(self, ticks, status_a="ongoing"):
        sessions = _ensure(self.batch)
        data = {"action": "save", f"row_{self.ea.pk}": "1", f"row_{self.eb.pk}": "1",
                f"status_{self.ea.pk}": status_a, f"status_{self.eb.pk}": "ongoing"}
        for n in ticks:
            data[f"present_{self.ea.pk}_{sessions[n - 1].pk}"] = "on"
        return self.client.post(_reverse("foundation:detail", args=[self.batch.pk]), data)

    def test_count_comes_from_the_grid(self):
        self.post([1])
        self.ea.refresh_from_db()
        self.assertEqual(self.ea.classes_attended, 1)

    def test_graduation_needs_every_class(self):
        self.post([1, 2], status_a="graduated")
        self.ea.refresh_from_db()
        self.assertEqual(self.ea.status, "ongoing")
        self.post([1, 2, 3], status_a="graduated")
        self.ea.refresh_from_db()
        self.assertEqual((self.ea.status, self.ea.graduated_on is not None), ("graduated", True))

    def test_certificate_only_for_graduates_in_own_church(self):
        url = _reverse("foundation:certificate", args=[self.ea.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.post([1, 2, 3], status_a="graduated")
        self.assertEqual(self.client.get(url).status_code, 200)
        other = _Church.objects.create(name="Other FS")
        _User.objects.create_user("fso", password="x", church=other, role="pastor")
        self.client.login(username="fso", password="x")
        self.assertEqual(self.client.get(url).status_code, 404)
