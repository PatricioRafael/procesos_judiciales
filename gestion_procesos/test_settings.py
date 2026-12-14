"""Pruebas aisladas. Nunca lee .env ni modifica el entorno del proceso."""
import secrets
import tempfile
from pathlib import Path

from .config.base import *  # noqa: F403

DEBUG = False
SECRET_KEY = secrets.token_urlsafe(64)
ALLOWED_HOSTS = ["testserver", "localhost"]
REQUIRE_ADMIN_OTP = False
REQUIRE_ANTIVIRUS = False
_temporal = tempfile.TemporaryDirectory(prefix="judicial-tests-")
MEDIA_ROOT = Path(_temporal.name) / "media"
STATIC_ROOT = Path(_temporal.name) / "static"
STATIC_ROOT.mkdir(exist_ok=True)
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
LOGGING = {}
# Los ensayos HTTP de bloqueo activan Axes. Client.login() no envía request.
AXES_ENABLED = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
