"""Configuración personal con HTTP local."""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .config.base import *  # noqa: F403
from .config.base import STORAGES


def secreto(variable):
    valor = Path(os.environ[variable]).read_text(encoding="utf-8").rstrip("\n")
    if len(valor) < 20 or "\n" in valor:
        raise ImproperlyConfigured(f"Revise {variable}.")
    return valor


DEBUG = False
ALLOWED_HOSTS = [
    "127.0.0.1",
    "localhost",
    "192.168.164.128",
]
SECRET_KEY = secreto("SECRET_KEY_FILE")
SESSION_COOKIE_NAME = "judicial_http_session"
CSRF_COOKIE_NAME = "judicial_http_csrf"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
TIME_ZONE = os.environ.get("HTTP_TIME_ZONE", "America/La_Paz")
try:
    SESSION_IDLE_TIMEOUT = int(os.environ.get("HTTP_IDLE_SECONDS", "1800"))
except ValueError:
    raise ImproperlyConfigured("HTTP_IDLE_SECONDS debe ser un número entero.") from None
if not 300 <= SESSION_IDLE_TIMEOUT <= 28800:
    raise ImproperlyConfigured("HTTP_IDLE_SECONDS debe estar entre 300 y 28800 segundos.")
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
REQUIRE_ANTIVIRUS = False
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
STORAGES = {**STORAGES, "staticfiles": {
    "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
}}
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": os.environ["DB_HOST"],
    "PORT": os.environ["DB_PORT"],
    "NAME": os.environ["DB_NAME"],
    "USER": os.environ["DB_USER"],
    "PASSWORD": secreto("DB_PASSWORD_FILE"),
    "OPTIONS": {"connect_timeout": 5, "sslmode": "disable"},
}}
if (DATABASES["default"]["HOST"] not in ("db", "127.0.0.1")
        or DATABASES["default"]["USER"] not in ("judicial_app", "judicial_migrador")):
    raise ImproperlyConfigured("El sistema requiere PostgreSQL local y un rol dedicado.")
