from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from people.models import Person
from people.tests import make_person

from .models import Cell, CellMembership, Department, DepartmentMembership, SeniorCell

PASSWORD = "pw12345!"


class StructureTestCase(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        self.other = Church.objects.create(name="Church B", city="Douala")
        self.pastor = User.objects.create_user(
            "pastor", password=PASSWORD, church=self.church, role=User.Role.PASTOR)
        User.objects.create_user(
            "member", password=PASSWORD, church=self.church, role=User.Role.MEMBER)
        self.client.login(username="pastor", password=PASSWORD)
        self.grace = make_person(self.church, "Grace", "Mensah", status="member")
        self.paul = make_person(self.church, "Paul", "Ndifor", status="member")


class AccessTests(StructureTestCase):
    def test_access_rules(self):
        url = reverse("structure:overview")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.logout()
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)
        self.client.login(username="member", password=PASSWORD)
        self.assertEqual(self.client.get(url).status_code, 403)


class CreateEditTests(StructureTestCase):
    def test_senior_cell_and_duplicate_name(self):
        url = reverse("structure:senior_cell_add")
        self.client.post(url, {"name": "Alpha Senior Cell", "leader": self.grace.pk})
        senior = SeniorCell.objects.get()
        self.assertEqual(senior.church, self.church)
        self.assertEqual(senior.leader, self.grace)
        response = self.client.post(url, {"name": "alpha senior cell"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already in use")
        self.assertEqual(SeniorCell.objects.count(), 1)

    def test_create_cell_with_leader_and_teacher(self):
        senior = SeniorCell.objects.create(church=self.church, name="Alpha")
        response = self.client.post(reverse("structure:cell_add"), {
            "name": "Grace Cell", "senior_cell": senior.pk,
            "leader": self.grace.pk, "bible_teacher": self.paul.pk,
        })
        cell = Cell.objects.get()
        self.assertRedirects(response, cell.get_absolute_url())
        self.assertEqual((cell.church, cell.senior_cell, cell.leader, cell.bible_teacher),
                         (self.church, senior, self.grace, self.paul))

    def test_leader_choices_are_limited_to_own_church(self):
        outsider = make_person(self.other, "Secret", "Person", status="member")
        response = self.client.post(reverse("structure:cell_add"), {
            "name": "Sneaky Cell", "leader": outsider.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Cell.objects.count(), 0)

    def test_edit_cell(self):
        cell = Cell.objects.create(church=self.church, name="Old Name")
        self.client.post(reverse("structure:cell_edit", args=[cell.pk]),
                         {"name": "New Name", "leader": self.grace.pk})
        cell.refresh_from_db()
        self.assertEqual(cell.name, "New Name")
        self.assertEqual(cell.leader, self.grace)


class ArchiveTests(StructureTestCase):
    def test_archive_and_restore(self):
        cell = Cell.objects.create(church=self.church, name="Grace Cell")
        url = reverse("structure:archive", args=["cell", cell.pk])
        self.client.post(url)
        cell.refresh_from_db()
        self.assertFalse(cell.is_active)
        overview = self.client.get(reverse("structure:overview"))
        self.assertEqual(overview.context["loose_cells"], [])
        self.assertContains(self.client.get(reverse("structure:archived")), "Grace Cell")
        self.client.post(url, {"next": "archived"})
        cell.refresh_from_db()
        self.assertTrue(cell.is_active)

    def test_other_church_is_invisible(self):
        cell = Cell.objects.create(church=self.other, name="Hidden Cell")
        self.assertEqual(self.client.get(reverse("structure:cell_detail", args=[cell.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("structure:cell_edit", args=[cell.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("structure:archive", args=["cell", cell.pk])).status_code, 404)
        cell.refresh_from_db()
        self.assertTrue(cell.is_active)


class DisplayTests(StructureTestCase):
    def test_overview_groups_cells(self):
        senior = SeniorCell.objects.create(church=self.church, name="Alpha", leader=self.grace)
        cell = Cell.objects.create(church=self.church, senior_cell=senior, name="Grace Cell")
        Cell.objects.create(church=self.church, name="Loose Cell")
        CellMembership.objects.create(person=self.grace, cell=cell)
        CellMembership.objects.create(person=self.paul, cell=cell)
        response = self.client.get(reverse("structure:overview"))
        first = response.context["senior_cells"][0]
        self.assertEqual(first.active_cells[0].member_count, 2)
        self.assertEqual([c.name for c in response.context["loose_cells"]], ["Loose Cell"])
        self.assertContains(response, "Alpha")

    def test_department_detail_lists_members(self):
        department = Department.objects.create(church=self.church, name="Choir", head=self.grace)
        DepartmentMembership.objects.create(department=department, person=self.paul, role="assistant")
        response = self.client.get(reverse("structure:department_detail", args=[department.pk]))
        self.assertContains(response, "Grace Mensah")
        self.assertContains(response, "Paul Ndifor")
        self.assertContains(response, "Assistant")

    def test_person_profile_shows_cell_and_departments(self):
        cell = Cell.objects.create(church=self.church, name="Hope Cell", leader=self.grace)
        CellMembership.objects.create(person=self.grace, cell=cell)
        department = Department.objects.create(church=self.church, name="Media")
        DepartmentMembership.objects.create(department=department, person=self.grace)
        response = self.client.get(self.grace.get_absolute_url())
        self.assertContains(response, "Hope Cell")
        self.assertContains(response, "Media")
        self.assertContains(response, "Cell leader")
        response = self.client.get(self.paul.get_absolute_url())
        self.assertContains(response, "Not in a cell yet")


class SeedTests(StructureTestCase):
    def test_seed_structure_and_clear(self):
        for i in range(20):
            make_person(self.church, f"Demo{i}", "Person", status="member")
        call_command("seed_structure", stdout=StringIO())
        self.assertEqual(SeniorCell.objects.count(), 2)
        self.assertEqual(Cell.objects.count(), 6)
        self.assertEqual(Department.objects.count(), 4)
        call_command("seed_structure", "--clear", stdout=StringIO())
        self.assertEqual(Cell.objects.count(), 0)
        self.assertEqual(SeniorCell.objects.count(), 0)
        self.assertEqual(Department.objects.count(), 0)
