from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church


class FoundationTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Christ Embassy Buea", city="Buea")
        self.user = User.objects.create_user(
            username="pastor1", password="testpass123",
            church=self.church, role=User.Role.PASTOR,
        )

    def test_home_requires_login(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_logged_in_user_sees_church_and_role(self):
        self.client.login(username="pastor1", password="testpass123")
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Christ Embassy Buea")
        self.assertContains(response, "Pastor")

    def test_church_parent_is_optional(self):
        self.assertIsNone(self.church.parent)


class ThemeTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Christ Embassy Buea", city="Buea")
        self.user = User.objects.create_user(
            username="pastor1", password="testpass123",
            church=self.church, role=User.Role.PASTOR,
        )

    def test_static_assets_are_found(self):
        from django.contrib.staticfiles import finders
        for path in ("css/tokens.css", "css/layout.css", "css/components.css", "js/app.js"):
            self.assertIsNotNone(finders.find(path), path)

    def test_login_page_uses_auth_layout(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, '<div class="auth">')
        self.assertContains(response, "css/tokens.css")

    def test_home_shows_navigation_and_logout(self):
        self.client.login(username="pastor1", password="testpass123")
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Dashboard")
        self.assertContains(response, reverse("logout"))


class BrandingTests(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Christ Embassy Buea", city="Buea")
        self.user = User.objects.create_user(
            username="pastor1", password="testpass123",
            church=self.church, role=User.Role.PASTOR,
        )

    def test_logo_assets_exist(self):
        from django.contrib.staticfiles import finders
        for path in ("img/logo.png", "img/favicon.png"):
            self.assertIsNotNone(finders.find(path), path)

    def test_login_page_shows_logo_and_favicon(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, "img/logo.png")
        self.assertContains(response, "img/favicon.png")

    def test_sidebar_shows_logo_and_church_name(self):
        self.client.login(username="pastor1", password="testpass123")
        response = self.client.get(reverse("home"))
        self.assertContains(response, "img/logo.png")
        self.assertContains(response, "Christ Embassy Buea")


class ZoneBrandTests(TestCase):
    def test_login_shows_zone_branding(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, "BLW Cameroon Zone A")
        self.assertContains(response, "East and Central Africa Region")

    def test_brand_colours_come_from_the_logo(self):
        from django.contrib.staticfiles import finders
        with open(finders.find("css/tokens.css")) as f:
            css = f.read()
        self.assertIn("--color-primary: #a8191a;", css)
        self.assertIn("--color-accent: #b8862b;", css)


class BrandSettingTests(TestCase):
    def test_login_uses_brand_setting(self):
        from django.test import override_settings
        custom = {"name": "Test Zone", "product": "Test Product", "region": "Test Region"}
        with override_settings(BRAND=custom):
            response = self.client.get(reverse("login"))
        self.assertContains(response, "Test Zone")
        self.assertContains(response, "Test Product")


from django.test import TestCase as _TC  # noqa: E402
from django.urls import reverse as _rev  # noqa: E402

from accounts.models import User as _U  # noqa: E402
from cellreports.models import CellReport as _CR  # noqa: E402
from core.models import Church as _Ch  # noqa: E402
from people.models import Person as _P  # noqa: E402
from people.tests import make_person as _mk  # noqa: E402
from structure.models import Cell as _Cell, CellMembership as _CM, SeniorCell as _SC  # noqa: E402

_PW = "pw12345!x"


class ConfirmDeleteTests(_TC):
    def setUp(self):
        self.church = _Ch.objects.create(name="Church A", city="Buea")
        _U.objects.create_user("pastor", password=_PW, church=self.church, role=_U.Role.PASTOR)
        self.login = _U.objects.create_user("mem", password=_PW, church=self.church, role=_U.Role.MEMBER)
        self.person = _mk(self.church, "Mary", "Member", status=_P.Status.MEMBER, user=self.login)
        sc = _SC.objects.create(church=self.church, name="Alpha SC")
        self.cell = _Cell.objects.create(church=self.church, senior_cell=sc, name="Faith")
        self.client.login(username="pastor", password=_PW)

    def url(self, key, obj):
        return _rev("confirm_delete", args=[key, obj.pk])

    def test_page_loads(self):
        self.assertContains(self.client.get(self.url("person", self.person)), "Mary Member")

    def test_deactivate_keeps_the_person(self):
        self.client.post(self.url("person", self.person), {"action": "soft"})
        self.person.refresh_from_db()
        self.assertEqual(self.person.status, "inactive")

    def test_delete_needs_the_confirmation_box(self):
        self.client.post(self.url("person", self.person), {"action": "delete"})
        self.assertTrue(_P.objects.filter(pk=self.person.pk).exists())

    def test_delete_removes_person_and_login(self):
        self.client.post(self.url("person", self.person), {"action": "delete", "confirm": "on"})
        self.assertFalse(_P.objects.filter(pk=self.person.pk).exists())
        self.assertFalse(_U.objects.filter(username="mem").exists())

    def test_cell_delete_unassigns_members_but_keeps_people(self):
        _CM.objects.create(person=self.person, cell=self.cell)
        self.client.post(self.url("cell", self.cell), {"action": "delete", "confirm": "on"})
        self.assertFalse(_Cell.objects.filter(pk=self.cell.pk).exists())
        self.assertTrue(_P.objects.filter(pk=self.person.pk).exists())

    def test_cell_with_reports_is_protected_but_can_be_archived(self):
        _CR.objects.create(church=self.church, cell=self.cell)
        self.assertContains(self.client.get(self.url("cell", self.cell)), "cannot be deleted")
        self.client.post(self.url("cell", self.cell), {"action": "delete", "confirm": "on"})
        self.assertTrue(_Cell.objects.filter(pk=self.cell.pk).exists())
        self.client.post(self.url("cell", self.cell), {"action": "soft"})
        self.cell.refresh_from_db()
        self.assertFalse(self.cell.is_active)

    def test_staff_login_is_never_deleted_with_the_person(self):
        boss = _mk(self.church, "Boss", "Pastor", status=_P.Status.MEMBER,
                   user=_U.objects.create_user("boss", password=_PW, church=self.church, role=_U.Role.SECRETARY))
        self.client.post(self.url("person", boss), {"action": "delete", "confirm": "on"})
        self.assertTrue(_U.objects.filter(username="boss").exists())

    def test_other_church_is_404_and_members_are_blocked(self):
        other = _Ch.objects.create(name="Church B", city="Douala")
        theirs = _mk(other, "Their", "Person")
        self.assertEqual(self.client.get(self.url("person", theirs)).status_code, 404)
        self.client.logout()
        self.client.login(username="mem", password=_PW)
        self.assertEqual(self.client.get(self.url("person", self.person)).status_code, 403)


from structure.models import Department as _Dept  # noqa: E402


class DeleteButtonTests(_TC):
    def test_delete_links_appear_on_structure_pages(self):
        church = _Ch.objects.create(name="Church A", city="Buea")
        _U.objects.create_user("pastor", password=_PW, church=church, role=_U.Role.PASTOR)
        sc = _SC.objects.create(church=church, name="Alpha SC")
        cell = _Cell.objects.create(church=church, senior_cell=sc, name="Faith")
        dept = _Dept.objects.create(church=church, name="Ushers")
        self.client.login(username="pastor", password=_PW)
        self.assertContains(self.client.get(_rev("structure:overview")), f"/remove/senior-cell/{sc.pk}/")
        self.assertContains(self.client.get(_rev("structure:cell_detail", args=[cell.pk])), f"/remove/cell/{cell.pk}/")
        self.assertContains(self.client.get(_rev("structure:department_detail", args=[dept.pk])), f"/remove/department/{dept.pk}/")


from baptism.models import Baptism as _Bap  # noqa: E402
from people.tests import make_person as _mk  # noqa: E402


class PeopleBaptismDeleteButtonTests(_TC):
    def test_staff_see_delete_links(self):
        church = _Ch.objects.create(name="Church A", city="Buea")
        _U.objects.create_user("pastor", password=_PW, church=church, role=_U.Role.PASTOR)
        p = _mk(church, "Ada", "Obi")
        b = _Bap.objects.create(church=church, person=p, date="2026-12-01")
        self.client.login(username="pastor", password=_PW)
        self.assertContains(self.client.get(p.get_absolute_url()), f"/remove/person/{p.pk}/")
        self.assertContains(self.client.get("/people/"), f"/remove/person/{p.pk}/")
        self.assertContains(self.client.get(_rev("baptism:list")), f"/remove/baptism/{b.pk}/")

    def test_leader_does_not_see_delete(self):
        church = _Ch.objects.create(name="Church A", city="Buea")
        _U.objects.create_user("lead", password=_PW, church=church, role=_U.Role.UNIT_LEADER)
        p = _mk(church, "Ada", "Obi")
        self.client.login(username="lead", password=_PW)
        resp = self.client.get(p.get_absolute_url())
        if resp.status_code == 200:
            self.assertNotContains(resp, f"/remove/person/{p.pk}/")


class StatsFilterTests(_TC):
    def test_sum_and_count_work_on_dicts_and_objects(self):
        from core.templatetags.stats import count_attr, sum_attr

        class Obj:
            n = 3
        rows = [{"n": 2, "t": {"approved": True}}, {"n": 5, "t": {"approved": False}}]
        self.assertEqual(sum_attr(rows, "n"), 7)
        self.assertEqual(sum_attr([Obj(), Obj()], "n"), 6)
        self.assertEqual(count_attr(rows, "t.approved"), 1)
        self.assertEqual(sum_attr(None, "n"), 0)


class ModulePagesSmokeTests(_TC):
    def test_every_module_list_page_renders(self):
        church = _Ch.objects.create(name="Church A", city="Buea")
        _U.objects.create_user("pastor", password=_PW, church=church, role=_U.Role.PASTOR)
        self.client.login(username="pastor", password=_PW)
        for name in ["baptism:list", "finance:list", "finance:counts", "finance:summary", "finance:audit",
                     "partnership:summary", "messaging:list", "followup:list", "birthdays:list",
                     "cards:list", "awards:board", "cellreports:list"]:
            self.assertIn(self.client.get(_rev(name)).status_code, (200, 403), name)


from django.core.files.uploadedfile import SimpleUploadedFile as _Up  # noqa: E402


class ImportPeopleTests(_TC):
    def setUp(self):
        self.church = _Ch.objects.create(name="Church A", city="Buea")
        _U.objects.create_user("pastor", password=_PW, church=self.church, role=_U.Role.PASTOR)
        self.client.login(username="pastor", password=_PW)

    def upload(self, text):
        return self.client.post(_rev("import_people"), {"file": _Up("m.csv", text.encode(), "text/csv")})

    def test_imports_and_skips_duplicates(self):
        csv_text = ("Name,Phone,Status,Date of birth\n"
                    "Ada Obi,677000111,member,31/01/1990\n"
                    "Ben Eto Fon,677000222,worker,\n")
        self.upload(csv_text)
        self.assertEqual(_P.objects.filter(church=self.church).count(), 2)
        ben = _P.objects.get(first_name="Ben")
        self.assertEqual((ben.last_name, ben.status), ("Eto Fon", "worker"))
        self.upload(csv_text)
        self.assertEqual(_P.objects.filter(church=self.church).count(), 2)

    def test_bad_rows_do_not_stop_the_rest(self):
        self.upload("First name,Last name,Status\n,Nameless,member\nCara,Dee,nonsense\n")
        self.assertEqual(_P.objects.get(first_name="Cara").status, "member")

    def test_file_without_a_name_column_is_refused(self):
        self.upload("Phone\n677000111\n")
        self.assertEqual(_P.objects.filter(church=self.church).count(), 0)

    def test_only_staff_can_import(self):
        self.client.logout()
        _U.objects.create_user("mem", password=_PW, church=self.church, role=_U.Role.MEMBER)
        self.client.login(username="mem", password=_PW)
        self.assertEqual(self.client.get(_rev("import_people")).status_code, 403)


class OverviewCardsTests(_TC):
    def test_pastor_home_shows_stat_cards_and_tiles(self):
        church = _Ch.objects.create(name="Church OV", city="Buea")
        _U.objects.create_user("pov", password=_PW, church=church, role=_U.Role.PASTOR)
        self.client.login(username="pov", password=_PW)
        r = self.client.get(_rev("home"))
        self.assertContains(r, "stat-card")
        self.assertContains(r, "Quick actions")
