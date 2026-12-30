"""Tests de rotation des refresh tokens, de déconnexion et de révocation."""

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken


User = get_user_model()
REFRESH_COOKIE = "refresh_token"


@override_settings(CORS_ALLOWED_ORIGINS=["https://frontend.example"])
class RefreshAndLogoutApiTests(APITestCase):
    password = "SecurePass123!"

    def setUp(self):
        self.client.defaults["HTTP_ORIGIN"] = "https://frontend.example"
        self.user = User.objects.create_user(
            email="user@example.com",
            password=self.password,
            is_active=True,
        )
        self.login_url = reverse("login")
        self.refresh_url = reverse("token_refresh")
        self.logout_url = reverse("logout")

    def login_and_get_refresh_token(self):
        response = self.client.post(
            self.login_url,
            {"email": self.user.email, "password": self.password},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(REFRESH_COOKIE, response.cookies)
        self.assertTrue(response.cookies[REFRESH_COOKIE]["httponly"])
        return response.cookies[REFRESH_COOKIE].value

    def test_refresh_rotates_cookie_and_blacklists_previous_token(self):
        original_refresh = self.login_and_get_refresh_token()
        self.client.cookies[REFRESH_COOKIE] = original_refresh

        response = self.client.post(self.refresh_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn(REFRESH_COOKIE, response.cookies)
        rotated_refresh = response.cookies[REFRESH_COOKIE].value
        self.assertNotEqual(rotated_refresh, original_refresh)

        self.client.cookies[REFRESH_COOKIE] = original_refresh
        replay_response = self.client.post(self.refresh_url, {}, format="json")
        self.assertEqual(replay_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_without_cookie_is_rejected(self):
        response = self.client.post(self.refresh_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_revokes_refresh_token_and_deletes_cookie(self):
        refresh_token = self.login_and_get_refresh_token()
        self.client.cookies[REFRESH_COOKIE] = refresh_token

        logout_response = self.client.post(self.logout_url, {}, format="json")

        self.assertEqual(logout_response.status_code, status.HTTP_200_OK)
        self.assertEqual(logout_response.cookies[REFRESH_COOKIE]["max-age"], 0)
        self.client.cookies[REFRESH_COOKIE] = refresh_token
        refresh_response = self.client.post(self.refresh_url, {}, format="json")
        self.assertEqual(refresh_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_without_cookie_remains_successful_and_deletes_cookie(self):
        response = self.client.post(self.logout_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.cookies[REFRESH_COOKIE]["max-age"], 0)

    def test_refresh_rejects_invalid_cookie_and_expires_it(self):
        self.client.cookies[REFRESH_COOKIE] = "not-a-valid-token"

        response = self.client.post(self.refresh_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.cookies[REFRESH_COOKIE]["max-age"], 0)

    def test_password_change_revokes_all_sessions_and_deletes_cookie(self):
        first_login = self.client.post(
            self.login_url,
            {"email": self.user.email, "password": self.password},
            format="json",
        )
        first_refresh = first_login.cookies[REFRESH_COOKIE].value
        second_login = self.client.post(
            self.login_url,
            {"email": self.user.email, "password": self.password},
            format="json",
        )
        second_refresh = second_login.cookies[REFRESH_COOKIE].value
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {second_login.data['access']}"
        )

        response = self.client.patch(
            reverse("current_user"),
            {
                "current_password": self.password,
                "password": "NewSecurePass456!",
                "password_confirm": "NewSecurePass456!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.cookies[REFRESH_COOKIE]["max-age"], 0)
        outstanding_tokens = OutstandingToken.objects.filter(user=self.user)
        self.assertGreaterEqual(outstanding_tokens.count(), 2)
        self.assertEqual(
            BlacklistedToken.objects.filter(token__in=outstanding_tokens).count(),
            outstanding_tokens.count(),
        )

        self.client.credentials()
        for refresh_token in (first_refresh, second_refresh):
            with self.subTest(refresh_token=refresh_token):
                self.client.cookies[REFRESH_COOKIE] = refresh_token
                refresh_response = self.client.post(
                    self.refresh_url,
                    {},
                    format="json",
                )
                self.assertEqual(
                    refresh_response.status_code,
                    status.HTTP_401_UNAUTHORIZED,
                )


@override_settings(CORS_ALLOWED_ORIGINS=["https://frontend.example"])
class CookieOriginTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="origin@example.com", password="SecurePass123!", is_active=True,
        )

    def test_rejected_origins_cannot_rotate_or_revoke_cookie(self):
        invalid_origins = [
            None, "", "null", "https://attacker.example",
            "https://frontend.example.attacker.example",
            "http://frontend.example", "https://frontend.example:444",
            "https://frontend.example/path", "https://frontend.example?query=1",
            "https://frontend.example#fragment",
            "https://user@frontend.example", "https://frontend.example:invalid",
            "https://frontend.example https://attacker.example",
        ]
        for route in ("token_refresh", "logout"):
            for origin in invalid_origins:
                with self.subTest(route=route, origin=origin):
                    token = RefreshToken.for_user(self.user)
                    self.client.cookies[REFRESH_COOKIE] = str(token)
                    headers = {} if origin is None else {"HTTP_ORIGIN": origin}
                    # Même un Referer valide ne remplace pas un Origin invalide.
                    if origin is not None:
                        headers["HTTP_REFERER"] = "https://frontend.example/profile"
                    response = self.client.post(reverse(route), {}, **headers)
                    self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
                    self.assertNotIn(REFRESH_COOKIE, response.cookies)
                    self.assertFalse(
                        BlacklistedToken.objects.filter(token__jti=token["jti"]).exists()
                    )

    def test_trusted_origin_or_referer_accepts_cookie_operations(self):
        for route in ("token_refresh", "logout"):
            for headers in (
                {"HTTP_ORIGIN": "https://frontend.example"},
                {"HTTP_ORIGIN": "https://FRONTEND.example:443"},
                {"HTTP_REFERER": "https://frontend.example/profile?tab=security"},
            ):
                with self.subTest(route=route, headers=headers):
                    self.client.cookies[REFRESH_COOKIE] = str(RefreshToken.for_user(self.user))
                    response = self.client.post(reverse(route), {}, **headers)
                    self.assertEqual(response.status_code, status.HTTP_200_OK)

    @override_settings(CORS_ALLOWED_ORIGINS=["", "not-an-origin"])
    def test_invalid_allowlist_does_not_authorize_missing_headers(self):
        response = self.client.post(reverse("logout"), {})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_options_remains_available_for_cors_preflight(self):
        for route in ("token_refresh", "logout"):
            response = self.client.options(
                reverse(route), HTTP_ORIGIN="https://frontend.example",
                HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
