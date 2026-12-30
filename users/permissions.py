"""Contrôles des origines pour les opérations authentifiées par cookie."""

from urllib.parse import urlsplit

from django.conf import settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission


def _origin(value, *, referer=False):
    """Extrait une origine HTTP valide, sans accepter d'identifiants ni de liste."""
    if not value or any(char.isspace() or ord(char) < 32 for char in value):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or "\\" in value
            or parsed.fragment
        ):
            return None
        if not referer and (parsed.path or parsed.query):
            return None
        port = parsed.port
        return (
            parsed.scheme,
            parsed.hostname.lower(),
            port if port is not None else (443 if parsed.scheme == "https" else 80),
        )
    except ValueError:
        return None


class HasTrustedCookieOrigin(BasePermission):
    """Refuse les écritures par cookie depuis une origine non autorisée."""

    def has_permission(self, request, view):
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return True

        allowed = {
            origin for value in settings.CORS_ALLOWED_ORIGINS
            if (origin := _origin(value)) is not None
        }
        # Un Origin présent mais invalide ne doit jamais profiter du fallback.
        if "Origin" in request.headers:
            origin = _origin(request.headers["Origin"])
        else:
            origin = _origin(request.headers.get("Referer"), referer=True)

        if origin is None or origin not in allowed:
            # PermissionDenied garantit un 403 même sans authentification JWT.
            raise PermissionDenied("Origine de la requête non autorisée.")
        return True
