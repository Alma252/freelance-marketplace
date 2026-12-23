"""Deployment: health check, error pages, database scripts, first admin, proxy header."""
import os
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError, connection
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from accounts.models import User, is_admin
from accounts.ratelimit import get_client_ip

from .dbschema import migration_files


class HealthTests(TestCase):
    def test_ok(self):
        response = self.client.get("/health/")
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})

    def test_database_down(self):
        with mock.patch("FreelanceMarketplace.health.connection") as broken:
            broken.cursor.side_effect = OperationalError("secret host name")
            with self.assertLogs("FreelanceMarketplace.health", "ERROR"):
                response = self.client.get("/health/")
        self.assertEqual(response.status_code, 503)
        self.assertNotContains(response, "secret", status_code=503)


class ErrorPageTests(TestCase):
    def test_not_found(self):
        response = self.client.get("/no-such-page/")
        self.assertContains(response, "صفحه پیدا نشد", status_code=404)

    def test_forbidden_shows_the_reason(self):
        self.client.force_login(User.objects.create(
            first_name="A", last_name="B", email="a@example.com", password="!" * 40
        ))
        response = self.client.get(reverse("panel:dashboard"))
        self.assertContains(response, "۴۰۳", status_code=403)

    def test_unknown_host_is_a_bad_request(self):
        with self.assertLogs("django.security.DisallowedHost", "ERROR"):
            response = self.client.get("/", headers={"host": "evil.example"})
        self.assertContains(response, "۴۰۰", status_code=400)

    def test_server_error_page_needs_no_database(self):
        with self.assertNumQueries(0):
            self.assertIn("خطای سرور", render_to_string("500.html"))


class DatabaseScriptTests(TestCase):
    def test_every_migration_is_recorded(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT name FROM schema_migrations ORDER BY name")
            recorded = [row[0] for row in cursor.fetchall()]
        self.assertEqual(recorded, [path.name for path in migration_files()])


class CreateAdminTests(TestCase):
    def create(self, email, password):
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": password}):
            call_command("create_admin", email, stdout=StringIO())

    def test_creates_an_admin_who_can_log_in(self):
        self.create("Boss@example.com", "long-Unusual-91")
        user = User.objects.get(email="boss@example.com")
        self.assertTrue(is_admin(user))
        self.assertTrue(user.check_password("long-Unusual-91"))

    def test_weak_password_and_existing_account_are_refused(self):
        with self.assertRaises(CommandError):
            self.create("boss@example.com", "12345678")
        self.create("boss@example.com", "long-Unusual-91")
        with self.assertRaises(CommandError):
            self.create("BOSS@example.com", "long-Unusual-91")


class ClientAddressTests(TestCase):
    def test_forwarded_address_counts_only_behind_our_proxy(self):
        request = RequestFactory().get(
            "/", headers={"X-Forwarded-For": "6.6.6.6, 10.0.0.5"}, REMOTE_ADDR="172.18.0.2"
        )
        self.assertEqual(get_client_ip(request), "172.18.0.2")
        with override_settings(BEHIND_HTTPS_PROXY=True):
            self.assertEqual(get_client_ip(request), "10.0.0.5")


class MetricsTests(TestCase):
    def scrape(self, token="secret-token"):
        headers = {"authorization": f"Bearer {token}"} if token else {}
        return self.client.get("/metrics", headers=headers)

    def test_hidden_without_the_right_token(self):
        self.assertEqual(self.scrape().status_code, 404)  # not configured
        with override_settings(METRICS_TOKEN="secret-token"):
            self.assertEqual(self.scrape(token="").status_code, 404)
            self.assertEqual(self.scrape(token="wrong").status_code, 404)

    @override_settings(METRICS_TOKEN="secret-token")
    def test_requests_and_platform_figures(self):
        self.client.get("/login/")
        response = self.scrape()
        self.assertContains(
            response,
            'marketplace_http_requests_total{method="GET",status="200",view="accounts:login"}',
        )
        self.assertContains(response, "marketplace_database_up 1.0")
        self.assertContains(response, "marketplace_open_disputes 0.0")
        self.assertNotContains(response, 'view="metrics"')

    @override_settings(METRICS_TOKEN="secret-token")
    def test_database_down_is_reported_not_crashed(self):
        with mock.patch("FreelanceMarketplace.metrics._platform_figures",
                        side_effect=OperationalError("down")):
            with self.assertLogs("FreelanceMarketplace.metrics", "ERROR"):
                response = self.scrape()
        self.assertContains(response, "marketplace_database_up 0.0")

