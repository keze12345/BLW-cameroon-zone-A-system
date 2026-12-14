import datetime

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from attendance.models import Attendance, Service
from cellreports.models import CellReport
from core.models import Church
from partnership.models import Arm, Partnership
from people.models import Person
from structure.models import Cell, Department

from .boards import all_cards, cell_cards, department_cards, partnership_cards, span
from .models import Recognition


class AwardsTests(TestCase):
    def test_span(self):
        self.assertEqual(span(2026, 2), (datetime.date(2026, 2, 1), datetime.date(2026, 2, 28)))
        self.assertEqual(span(2026, 0), (datetime.date(2026, 1, 1), datetime.date(2026, 12, 31)))

    def test_partnership_ranked_per_arm_and_scoped_to_church(self):
        a, b = Church.objects.create(name="A"), Church.objects.create(name="B")
        arm = Arm.objects.create(name="Healing School")
        ann = Person.objects.create(church=a, first_name="Ann", last_name="X")
        bob = Person.objects.create(church=a, first_name="Bob", last_name="Y")
        eve = Person.objects.create(church=b, first_name="Eve", last_name="Z")
        d = datetime.date(2026, 3, 5)
        for p, amt, ch in ((ann, 5000, a), (bob, 9000, a), (ann, 2000, a), (eve, 99999, b)):
            Partnership.objects.create(church=ch, arm=arm, person=p, amount=amt, date=d)
        cards = partnership_cards(a, *span(2026, 3))
        self.assertEqual(cards[0]["tables"][0]["rows"], [("Bob Y", 9000), ("Ann X", 7000)])
        self.assertEqual(cards[1]["title"], "Healing School")

    def test_cell_of_the_year_uses_points_and_ignores_drafts(self):
        ch = Church.objects.create(name="C")
        faith = Cell.objects.create(church=ch, name="Faith")
        hope = Cell.objects.create(church=ch, name="Hope")
        d = datetime.date(2026, 3, 5)
        CellReport.objects.create(church=ch, cell=faith, date=d, saved=4, status="reviewed")
        CellReport.objects.create(church=ch, cell=hope, date=d, saved=50, status="draft")
        rows = cell_cards(ch, *span(2026, 3))[0]["tables"][0]["rows"]
        self.assertEqual(len(rows), 1)
        self.assertIn("Faith", rows[0][0])
        self.assertEqual(rows[0][1], 4 * 5 + 2)  # 4 saved, 1 report

    def test_department_of_the_year_by_attendance_rate(self):
        ch = Church.objects.create(name="D")
        head = Person.objects.create(church=ch, first_name="Hed", last_name="One")
        Department.objects.create(church=ch, name="Choir", head=head)
        s = Service.objects.create(church=ch, name="Sunday", date=datetime.date(2026, 3, 1))
        Attendance.objects.create(service=s, person=head, method="usher")
        rows = department_cards(ch, *span(2026, 3))[0]["tables"][0]["rows"]
        self.assertEqual(rows, [("Choir", 100)])

    def test_every_board_runs_on_an_empty_church(self):
        ch = Church.objects.create(name="Empty")
        self.assertTrue(all_cards(ch, *span(2026, 0)))


class RecognitionTests(TestCase):
    def setUp(self):
        self.a, self.b = Church.objects.create(name="A"), Church.objects.create(name="B")
        self.pastor = User.objects.create_user("pa", password="x", church=self.a, role="pastor")
        self.member = User.objects.create_user("me", password="x", church=self.a, role="member")

    def test_pastor_adds_and_member_is_blocked(self):
        data = {"category": "pillar", "recipient": "Mama Grace", "year": 2026, "month": 0}
        self.client.login(username="me", password="x")
        self.assertEqual(self.client.post(reverse("awards:add"), data).status_code, 403)
        self.client.login(username="pa", password="x")
        self.client.post(reverse("awards:add"), data)
        self.assertEqual(Recognition.objects.get().church, self.a)

    def test_cannot_delete_another_churchs_recognition(self):
        r = Recognition.objects.create(church=self.b, year=2026, category="pillar", recipient="X")
        self.client.login(username="pa", password="x")
        self.assertEqual(self.client.post(reverse("awards:delete", args=[r.pk])).status_code, 404)
