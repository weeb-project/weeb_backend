import base64
import binascii
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import migrations, models


def _key_for_version(key_version):
    encoded_key = settings.TOTP_ENCRYPTION_KEYS.get(str(key_version))
    if encoded_key is None:
        encoded_key = settings.TOTP_ENCRYPTION_KEYS.get(key_version)
    if encoded_key is None:
        raise ImproperlyConfigured(
            "TOTP_ENCRYPTION_KEYS doit contenir la clé active avant de migrer "
            "des secrets TOTP existants."
        )
    try:
        key = base64.b64decode(encoded_key, altchars=b"-_", validate=True)
    except (binascii.Error, TypeError, ValueError) as exc:
        raise ImproperlyConfigured("La clé de chiffrement TOTP est invalide.") from exc
    if len(key) != 32:
        raise ImproperlyConfigured(
            "La clé de chiffrement TOTP doit contenir exactement 32 octets."
        )
    return key


def _associated_data(user_public_id):
    return f"users.CustomUser.totp_secret:{user_public_id}".encode("utf-8")


def encrypt_existing_secrets(apps, schema_editor):
    CustomUser = apps.get_model("users", "CustomUser")
    key_version = settings.TOTP_ENCRYPTION_ACTIVE_KEY_VERSION

    for user in CustomUser.objects.exclude(totp_secret="").iterator():
        nonce = os.urandom(12)
        user.totp_secret_ciphertext = AESGCM(_key_for_version(key_version)).encrypt(
            nonce,
            user.totp_secret.encode("ascii"),
            _associated_data(user.public_id),
        )
        user.totp_secret_nonce = nonce
        user.totp_secret_key_version = key_version
        user.save(update_fields=[
            "totp_secret_ciphertext",
            "totp_secret_nonce",
            "totp_secret_key_version",
        ])


def decrypt_existing_secrets(apps, schema_editor):
    CustomUser = apps.get_model("users", "CustomUser")

    for user in CustomUser.objects.exclude(totp_secret_ciphertext=None).iterator():
        plaintext = AESGCM(_key_for_version(user.totp_secret_key_version)).decrypt(
            bytes(user.totp_secret_nonce),
            bytes(user.totp_secret_ciphertext),
            _associated_data(user.public_id),
        )
        user.totp_secret = plaintext.decode("ascii")
        user.save(update_fields=["totp_secret"])


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0004_customuser_is_two_factor_enabled_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="customuser",
            name="totp_secret_ciphertext",
            field=models.BinaryField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="customuser",
            name="totp_secret_nonce",
            field=models.BinaryField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="customuser",
            name="totp_secret_key_version",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.RunPython(
            encrypt_existing_secrets,
            reverse_code=decrypt_existing_secrets,
        ),
        migrations.RemoveField(
            model_name="customuser",
            name="totp_secret",
        ),
        migrations.AddConstraint(
            model_name="customuser",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        totp_secret_ciphertext__isnull=True,
                        totp_secret_nonce__isnull=True,
                        totp_secret_key_version__isnull=True,
                    )
                    | models.Q(
                        totp_secret_ciphertext__isnull=False,
                        totp_secret_nonce__isnull=False,
                        totp_secret_key_version__isnull=False,
                    )
                ),
                name="complete_customuser_totp_secret",
            ),
        ),
    ]
