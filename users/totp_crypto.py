"""Chiffrement applicatif des secrets TOTP."""

import base64
import binascii
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


NONCE_LENGTH = 12
KEY_LENGTH = 32


class TotpSecretDecryptionError(Exception):
    """Le secret TOTP ne peut pas être authentifié ou déchiffré."""


@dataclass(frozen=True)
class EncryptedTotpSecret:
    ciphertext: bytes
    nonce: bytes
    key_version: int


def _decode_key(encoded_key, key_version):
    try:
        key = base64.b64decode(encoded_key, altchars=b"-_", validate=True)
    except (binascii.Error, TypeError, ValueError) as exc:
        raise ImproperlyConfigured(
            f"La clé TOTP de version {key_version} n'est pas une valeur base64 valide."
        ) from exc

    if len(key) != KEY_LENGTH:
        raise ImproperlyConfigured(
            f"La clé TOTP de version {key_version} doit contenir exactement 32 octets."
        )
    return key


def _get_key(key_version):
    encoded_key = settings.TOTP_ENCRYPTION_KEYS.get(str(key_version))
    if encoded_key is None:
        encoded_key = settings.TOTP_ENCRYPTION_KEYS.get(key_version)
    if encoded_key is None:
        raise ImproperlyConfigured(
            f"Aucune clé de chiffrement TOTP n'est configurée pour la version {key_version}."
        )
    return _decode_key(encoded_key, key_version)


def _associated_data(user_public_id):
    return f"users.CustomUser.totp_secret:{user_public_id}".encode("utf-8")


def encrypt_totp_secret(secret, user_public_id):
    """Chiffre un secret TOTP avec la version de clé active."""
    key_version = settings.TOTP_ENCRYPTION_ACTIVE_KEY_VERSION
    nonce = os.urandom(NONCE_LENGTH)
    ciphertext = AESGCM(_get_key(key_version)).encrypt(
        nonce,
        secret.encode("ascii"),
        _associated_data(user_public_id),
    )
    return EncryptedTotpSecret(ciphertext, nonce, key_version)


def decrypt_totp_secret(ciphertext, nonce, key_version, user_public_id):
    """Authentifie puis déchiffre un secret TOTP stocké en base."""
    components = (ciphertext, nonce, key_version)
    if all(component is None for component in components):
        return None
    if any(component is None for component in components):
        raise TotpSecretDecryptionError(
            "Le secret TOTP stocké est incomplet."
        )

    try:
        plaintext = AESGCM(_get_key(key_version)).decrypt(
            bytes(nonce),
            bytes(ciphertext),
            _associated_data(user_public_id),
        )
        return plaintext.decode("ascii")
    except (InvalidTag, UnicodeDecodeError, ValueError) as exc:
        raise TotpSecretDecryptionError(
            "Le secret TOTP stocké est invalide ou a été altéré."
        ) from exc
