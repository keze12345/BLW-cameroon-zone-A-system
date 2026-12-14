from django.test import TestCase

from accounts.models import User
from core.models import Church
from people.tests import make_person

from .models import Baptism


class BaptismTests(TestCase):
    def setUp(self):
        church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password="pw12345!", church=church, role=User.Role.PASTOR)
        self.client.login(username="pastor", password="pw12345!")
        self.grace = make_person(church)

    def test_add_candidate_and_list(self):
        response = self.client.post("/baptism/new/", {
            "person": self.grace.pk, "date": "2026-01-10", "status": "baptised"})
        self.assertRedirects(response, "/baptism/")
        self.assertEqual(Baptism.objects.get().person, self.grace)
        self.assertContains(self.client.get("/baptism/"), "Not yet")


import datetime as _dt  # noqa: E402

from django.test import TestCase as _TC  # noqa: E402
from django.urls import reverse as _reverse  # noqa: E402

from accounts.models import User as _User  # noqa: E402
from core.models import Church as _Church  # noqa: E402
from foundation.models import Batch as _Batch, Enrolment as _Enrolment  # noqa: E402
from people.models import Person as _Person  # noqa: E402

from .models import Baptism as _Baptism  # noqa: E402


class BaptismRegisterTests(_TC):
    def setUp(self):
        self.church = _Church.objects.create(name="B Church")
        self.pastor = _User.objects.create_user("bp", password="x", church=self.church, role="pastor")
        self.client.login(username="bp", password="x")

    def person(self, n):
        return _Person.objects.create(church=self.church, first_name=f"P{n}", last_name="X")

    def test_register_numbers_only_when_baptised_and_sequential(self):
        d = _dt.date(2026, 3, 1)
        sched = _Baptism.objects.create(church=self.church, person=self.person(0), date=d)
        a = _Baptism.objects.create(church=self.church, person=self.person(1), date=d, status="baptised")
        b = _Baptism.objects.create(church=self.church, person=self.person(2), date=d, status="baptised")
        self.assertEqual((sched.register_number, a.register_number, b.register_number),
                         ("", "B-2026-001", "B-2026-002"))
        sched.status = "baptised"
        sched.save()
        self.assertEqual(sched.register_number, "B-2026-003")

    def test_certificate_only_when_baptised(self):
        d = _dt.date(2026, 3, 1)
        s = _Baptism.objects.create(church=self.church, person=self.person(1), date=d)
        done = _Baptism.objects.create(church=self.church, person=self.person(2), date=d, status="baptised")
        self.assertEqual(self.client.get(_reverse("baptism:certificate", args=[s.pk])).status_code, 404)
        self.assertEqual(self.client.get(_reverse("baptism:certificate", args=[done.pk])).status_code, 200)

    def test_graduates_appear_in_ready_list(self):
        p = self.person(1)
        batch = _Batch.objects.create(church=self.church, name="B1")
        _Enrolment.objects.create(batch=batch, person=p, status="graduated")
        r = self.client.get(_reverse("baptism:list"))
        self.assertEqual(r.context["stats"]["waiting"], 1)
        _Baptism.objects.create(church=self.church, person=p)
        r = self.client.get(_reverse("baptism:list"))
        self.assertEqual(r.context["stats"]["waiting"], 0)
