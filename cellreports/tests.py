from django.test import TestCase

from accounts.models import User
from core.models import Church
from partnership.models import Arm
from people.tests import make_person
from structure.models import Cell, CellMembership, SeniorCell

from .models import CellReport

PASSWORD = "pw12345!"
RANGE = "period=custom&from=2026-12-01&to=2026-12-31"
NUMBERS = ["total_attendance", "first_timers", "saved", "filled_with_holy_ghost", "offerings", "tithes",
           "thanksgiving", "seed", "first_fruit", "number_of_partners",
           "brethren_in_activity_department", "brethren_with_responsibility"]


class CellReportTests(TestCase):
    def setUp(self):
        church = Church.objects.create(name="Church A", city="Buea")

        def login_for(name):
            return User.objects.create_user(name, password=PASSWORD, church=church, role=User.Role.MEMBER)

        User.objects.create_user("pastor", password=PASSWORD, church=church, role=User.Role.PASTOR)
        zion = SeniorCell.objects.create(
            church=church, name="Zion", leader=make_person(church, "Samuel", "Fon", user=login_for("senior")))
        self.faith = Cell.objects.create(
            church=church, name="Faith", senior_cell=zion,
            leader=make_person(church, "Paul", "Ndifor", user=login_for("leader")))
        self.hope = Cell.objects.create(
            church=church, name="Hope", leader=make_person(church, "Ruth", "Eyong", user=login_for("other")))
        self.grace = make_person(church)
        CellMembership.objects.create(cell=self.faith, person=self.grace)
        Arm.objects.create(name="Healing School")

    def login(self, name):
        self.client.login(username=name, password=PASSWORD)

    def create(self, username, cell):
        self.login(username)
        self.client.post("/cell-reports/new/", {
            "cell": cell.pk, "date": "2026-12-09", "meeting_type": "Wednesday meeting"})
        return CellReport.objects.get(cell=cell)

    def data(self, report, action="draft", **extra):
        data = {"action": action, **{name: 0 for name in NUMBERS}}
        for i, row in enumerate(report.activities.all()):
            data.update({f"activities-{i}-id": row.pk, f"activities-{i}-report": report.pk,
                         f"activities-{i}-name": row.name, f"activities-{i}-time": "10:00",
                         f"activities-{i}-handled_by": "Paul"})
        for i, row in enumerate(report.partnerships.all()):
            data.update({f"partnerships-{i}-id": row.pk, f"partnerships-{i}-report": report.pk,
                         f"partnerships-{i}-amount": 2000})
        for prefix, count in (("activities", report.activities.count()),
                              ("partnerships", report.partnerships.count()), ("souls", 0)):
            data.update({f"{prefix}-TOTAL_FORMS": count, f"{prefix}-INITIAL_FORMS": count,
                         f"{prefix}-MIN_NUM_FORMS": 0, f"{prefix}-MAX_NUM_FORMS": 1000})
        data.update(extra)
        return data

    def submit(self, username, cell):
        report = self.create(username, cell)
        self.client.post(f"/cell-reports/{report.pk}/edit/",
                         self.data(report, action="submit", total_attendance=5, offerings=3000))
        report.refresh_from_db()
        return report

    def approve(self, report, action="approve"):
        return self.client.post(f"/cell-reports/{report.pk}/approve/", {"action": action})

    def test_new_report_gets_standard_rows(self):
        report = self.create("leader", self.faith)
        self.assertEqual(report.activities.count(), 10)
        self.assertEqual(report.partnerships.count(), 1)

    def test_leader_can_edit_until_approved(self):
        report = self.submit("leader", self.faith)
        self.assertEqual(report.status, "submitted")
        url = f"/cell-reports/{report.pk}/edit/"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, self.data(report, action="save", total_attendance=6, offerings=7000))
        report.refresh_from_db()
        self.assertEqual((report.status, report.total_attendance, report.offerings), ("submitted", 6, 7000))

        self.login("senior")
        self.approve(report)
        report.refresh_from_db()
        self.assertEqual(report.status, "reviewed")

        self.login("leader")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.post(url, self.data(report, action="save", total_attendance=9))
        report.refresh_from_db()
        self.assertEqual(report.total_attendance, 6)

    def test_senior_leader_sees_only_cells_under_his_senior_cell(self):
        mine = self.submit("leader", self.faith)
        theirs = self.submit("other", self.hope)
        self.login("senior")
        self.assertEqual(self.client.get(f"/cell-reports/{mine.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/cell-reports/{theirs.pk}/").status_code, 404)
        self.assertEqual(self.approve(theirs).status_code, 404)
        self.assertEqual(self.client.get(f"/cell-reports/?{RANGE}").context["kpi"]["cells"], 1)

    def test_cell_leader_sees_only_own_cell_and_cannot_approve(self):
        report = self.submit("leader", self.faith)
        self.assertEqual(self.client.get(f"/cell-reports/?{RANGE}").context["kpi"]["cells"], 1)
        self.assertEqual(self.approve(report).status_code, 403)
        self.login("other")
        self.assertEqual(self.client.get(f"/cell-reports/{report.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/cell-reports/{report.pk}/edit/").status_code, 404)

    def test_admin_approves_only_when_there_is_no_senior_leader(self):
        with_senior = self.submit("leader", self.faith)
        without = self.submit("other", self.hope)
        self.login("pastor")
        self.assertEqual(self.approve(with_senior).status_code, 403)
        self.approve(without)
        without.refresh_from_db()
        self.assertEqual(without.status, "reviewed")
        self.approve(without, "undo")
        without.refresh_from_db()
        self.assertEqual(without.status, "submitted")

    def test_admin_sees_everything_and_writes_a_remark(self):
        report = self.submit("leader", self.faith)
        self.login("pastor")
        response = self.client.get(f"/cell-reports/?{RANGE}")
        self.assertEqual(response.context["kpi"]["cells"], 2)
        self.assertEqual({m["cell"].name for m in response.context["missing"]}, {"Hope"})
        self.assertEqual((response.context["kpi"]["attendance"], response.context["kpi"]["partner"]), (5, 2000))
        self.client.post(f"/cell-reports/{report.pk}/remark/", {"remark": "Well done"})
        report.refresh_from_db()
        self.assertEqual(report.pastor_remark, "Well done")
        self.assertEqual(self.client.get("/cell-reports/new/").status_code, 403)

    def test_csv_export(self):
        self.submit("leader", self.faith)
        self.login("pastor")
        response = self.client.get(f"/cell-reports/?{RANGE}&export=csv")
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertContains(response, "Faith")
