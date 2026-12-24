from datetime import timedelta

from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .access import ROLES, SELLER
from .models import AccountControl, CustomUser, Seller


class SignOutTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="session-test")
        self.client = Client(enforce_csrf_checks=True)

    def login(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

    def assert_login_page(self, response):
        self.assertRedirects(response, reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(self.client.get(reverse("login")), "Iniciar sesión")

    def test_each_profile_and_technical_admin(self):
        for role in (*ROLES, "Técnico"):
            with self.subTest(role=role):
                if role == "Técnico":
                    self.user.is_superuser = self.user.is_staff = True
                    self.user.save()
                else:
                    self.user.groups.set([Group.objects.get(name=role)])
                if role == SELLER:
                    Seller.objects.create(name="Session", user=self.user)
                self.login()
                url = reverse("admin:logout" if role == "Técnico" else "logout")
                self.assertContains(self.client.get(url), "Cerrar sesión")
                self.assertIn("_auth_user_id", self.client.session)
                token = self.client.cookies["csrftoken"].value
                self.assert_login_page(self.client.post(url + "?next=/pedidos/", {"csrfmiddlewaretoken": token}))
                self.assert_login_page(self.client.get(url))
                self.assert_login_page(self.client.post(url, {"csrfmiddlewaretoken": "stale"}))

    def test_stale_tab_requires_confirmation_if_still_connected(self):
        self.login()
        url = reverse("logout")
        self.assertRedirects(self.client.post(url), url)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.post(reverse("order_new")).status_code, 403)

    def test_expired_message_is_shown_once_on_login(self):
        self.login()
        AccountControl.objects.create(user=self.user, expires_at=timezone.now()-timedelta(minutes=1))
        response = self.client.get(reverse("dashboard"), follow=True)
        self.assertContains(response, "La cuenta temporal venció.")
        self.assertNotContains(self.client.get(reverse("login")), "La cuenta temporal venció.")
