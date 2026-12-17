import base64

import pyotp
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from users.totp_crypto import (
    TotpSecretDecryptionError,
    decrypt_totp_secret,
    encrypt_totp_secret,
)


User = get_user_model()
TEST_KEY = base64.b64encode(b"0" * 32).decode("ascii")
TEST_KEYRING = {"7": TEST_KEY}


@override_settings(
    TOTP_ENCRYPTION_KEYS=TEST_KEYRING,
    TOTP_ENCRYPTION_ACTIVE_KEY_VERSION=7,
)
class TotpEncryptionTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="totp@example.com",
            password="SecurePass123!",
            is_active=True,
        )

    def test_encrypts_and_authenticates_secret(self):
        encrypted = encrypt_totp_secret("JBSWY3DPEHPK3PXP", self.user.public_id)

        self.assertNotIn(b"JBSWY3DPEHPK3PXP", encrypted.ciphertext)
        self.assertEqual(len(encrypted.nonce), 12)
        self.assertEqual(encrypted.key_version, 7)
        self.assertEqual(
            decrypt_totp_secret(
                encrypted.ciphertext,
                encrypted.nonce,
                encrypted.key_version,
                self.user.public_id,
            ),
            "JBSWY3DPEHPK3PXP",
        )

    def test_rejects_an_altered_ciphertext(self):
        encrypted = encrypt_totp_secret("JBSWY3DPEHPK3PXP", self.user.public_id)
        altered = encrypted.ciphertext[:-1] + bytes([encrypted.ciphertext[-1] ^ 1])

        with self.assertRaises(TotpSecretDecryptionError):
            decrypt_totp_secret(
                altered,
                encrypted.nonce,
                encrypted.key_version,
                self.user.public_id,
            )

    def test_setup_only_persists_encrypted_components(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(reverse("two_factor_setup"), format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        secret = response.data["secret"]
        self.user.refresh_from_db()
        self.assertFalse(hasattr(self.user, "totp_secret"))
        self.assertNotIn(secret.encode("ascii"), bytes(self.user.totp_secret_ciphertext))
        self.assertEqual(len(self.user.totp_secret_nonce), 12)
        self.assertEqual(self.user.totp_secret_key_version, 7)
        self.assertEqual(
            decrypt_totp_secret(
                self.user.totp_secret_ciphertext,
                self.user.totp_secret_nonce,
                self.user.totp_secret_key_version,
                self.user.public_id,
            ),
            secret,
        )

    def test_encrypted_secret_is_used_to_confirm_and_disable_totp(self):
        self.client.force_authenticate(user=self.user)
        setup_response = self.client.post(reverse("two_factor_setup"), format="json")
        code = pyotp.TOTP(setup_response.data["secret"]).now()

        confirm_response = self.client.post(
            reverse("two_factor_confirm"),
            {"code": code},
            format="json",
        )
        self.assertEqual(confirm_response.status_code, status.HTTP_200_OK)

        disable_response = self.client.post(
            reverse("two_factor_disable"),
            {"code": code},
            format="json",
        )
        self.assertEqual(disable_response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.totp_secret_ciphertext)
        self.assertIsNone(self.user.totp_secret_nonce)
        self.assertIsNone(self.user.totp_secret_key_version)
        self.assertFalse(self.user.is_two_factor_enabled)
