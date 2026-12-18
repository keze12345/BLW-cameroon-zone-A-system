from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from people.tests import make_person
from structure.models import Cell, Department, SeniorCell

PW = "pass12345!"


class TabsBase(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        self.other = Church.objects.create(name="Church B", city="Douala")
        User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.client.login(username="pastor", password=PW)
        self.sc = SeniorCell.objects.create(church=self.church, name="Alpha")
        self.cell = Cell.objects.create(church=self.church, senior_cell=self.sc, name="Faith")
        self.dept = Department.objects.create(church=self.church, name="Ushers")
        self.ada = make_person(self.church, "Ada", "Obi")
        self.stranger = make_person(self.other, "Eve", "Zed")


class StructureTabTests(TabsBase):
    def test_pages_open(self):
        for name, args in [("structure:overview", []), ("structure:departments", []),
                           ("structure:senior_cells", []), ("structure:cells", []),
                           ("structure:leaders", []), ("structure:assign", ["cells"]),
                           ("structure:assign", ["senior-cells"]), ("structure:assign", ["departments"])]:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)

    def test_unknown_assign_kind_is_404(self):
        self.assertEqual(self.client.get(reverse("structure:assign", args=["nonsense"])).status_code, 404)

    def test_assign_cell_leader_and_teacher(self):
        self.client.post(reverse("structure:assign", args=["cells"]),
                         {f"leader_{self.cell.pk}": self.ada.pk, f"bible_teacher_{self.cell.pk}": ""})
        self.cell.refresh_from_db()
        self.assertEqual(self.cell.leader_id, self.ada.pk)
        self.assertIsNone(self.cell.bible_teacher_id)

    def test_assign_can_clear_a_leader(self):
        self.cell.leader = self.ada
        self.cell.save()
        self.client.post(reverse("structure:assign", args=["cells"]), {f"leader_{self.cell.pk}": ""})
        self.cell.refresh_from_db()
        self.assertIsNone(self.cell.leader_id)

    def test_assign_ignores_people_from_another_church(self):
        self.client.post(reverse("structure:assign", args=["cells"]), {f"leader_{self.cell.pk}": self.stranger.pk})
        self.cell.refresh_from_db()
        self.assertIsNone(self.cell.leader_id)

    def test_assign_senior_cell_and_department(self):
        self.client.post(reverse("structure:assign", args=["senior-cells"]), {f"leader_{self.sc.pk}": self.ada.pk})
        self.client.post(reverse("structure:assign", args=["departments"]), {f"head_{self.dept.pk}": self.ada.pk})
        self.sc.refresh_from_db(); self.dept.refresh_from_db()
        self.assertEqual(self.sc.leader_id, self.ada.pk)
        self.assertEqual(self.dept.head_id, self.ada.pk)

    def test_leaders_page_lists_leaders(self):
        self.cell.leader = self.ada
        self.cell.save()
        self.assertContains(self.client.get(reverse("structure:leaders")), "Ada Obi")

    def test_cells_filter_no_leader(self):
        self.assertContains(self.client.get(reverse("structure:cells") + "?filter=noleader"), "Faith")
        self.cell.leader = self.ada
        self.cell.save()
        self.assertNotContains(self.client.get(reverse("structure:cells") + "?filter=noleader"), "Faith")

    def test_non_staff_cannot_assign(self):
        self.client.logout()
        User.objects.create_user("lead", password=PW, church=self.church, role=User.Role.UNIT_LEADER)
        self.client.login(username="lead", password=PW)
        resp = self.client.post(reverse("structure:assign", args=["cells"]), {f"leader_{self.cell.pk}": self.ada.pk})
        self.assertIn(resp.status_code, (302, 403))
        self.cell.refresh_from_db()
        self.assertIsNone(self.cell.leader_id)
