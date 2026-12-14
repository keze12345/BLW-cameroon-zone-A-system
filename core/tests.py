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
