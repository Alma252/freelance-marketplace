import re

from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .models import User

PASSWORD = "Strong-pass-2026"


class AuthTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            "sara@example.com", PASSWORD, first_name="Sara", last_name="Karimi"
        )

    def setUp(self):
        cache.clear()  # the rate limiter counts in the cache

    def login(self, email="sara@example.com", password=PASSWORD):
        return self.client.post(
            reverse("accounts:login"), {"username": email, "password": password}
        )

    def sign_up(self, **changes):
        data = {
            "first_name": "Ali", "last_name": "Rezaei", "email": "ali@example.com",
            "password1": PASSWORD, "password2": PASSWORD,
        }
        return self.client.post(reverse("accounts:signup"), {**data, **changes})

    def test_sign_up_and_login(self):
        self.assertRedirects(self.sign_up(), reverse("accounts:login"))
        self.assertTrue(User.objects.get(email="ali@example.com").password.startswith("argon2"))
        self.assertEqual(self.login("Ali@Example.com").status_code, 302)

    def test_invalid_sign_ups(self):
        for changes in (
            {"email": "SARA@example.com"}, {"password2": "other"},
            {"password1": "12345678", "password2": "12345678"}, {"first_name": ""},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.sign_up(**changes).status_code, 200)
        self.assertEqual(User.objects.count(), 1)

    def test_failures_do_not_reveal_whether_the_account_exists(self):
        User.objects.create_user(
            "blocked@example.com", PASSWORD, first_name="B", last_name="B", status="blocked"
        )
        errors = [
            self.login(email, password).context["form"].non_field_errors()
            for email, password in (
                ("sara@example.com", "wrong"), ("nobody@example.com", "wrong"),
                ("blocked@example.com", PASSWORD),
            )
        ]
        self.assertTrue(errors[0])
        self.assertTrue(errors[0] == errors[1] == errors[2])

    def test_login_is_rate_limited(self):
        for _ in range(5):
            self.login(password="wrong")
        self.assertEqual(self.login().status_code, 429)

    def test_logout_needs_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.client.post(reverse("accounts:logout"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_password_reset_link_works_once(self):
        self.client.post(reverse("accounts:password_reset"), {"email": "sara@example.com"})
        link = re.search(r"/reset/\S+", mail.outbox[0].body).group()
        form_page = self.client.get(link, follow=True).request["PATH_INFO"]
        new = "Another-pass-2026"
        self.client.post(form_page, {"new_password1": new, "new_password2": new})
        self.assertEqual(self.login(password=new).status_code, 302)
        self.client.post(reverse("accounts:logout"))
        self.assertFalse(self.client.get(link, follow=True).context["validlink"])

    def test_reset_for_an_unknown_address_looks_the_same(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "x@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(mail.outbox, [])
