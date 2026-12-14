"""Entorno local explícito. No usar con datos institucionales."""
from decouple import Config, RepositoryEnv, RepositoryEmpty
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import BASE_DIR, base_postgres

_env = BASE_DIR / ".env"
_config = Config(RepositoryEnv(str(_env)) if _env.is_file() else RepositoryEmpty())
DEBUG = _config("DEBUG", default=False, cast=bool)
if not DEBUG:
    raise ImproperlyConfigured("El módulo de desarrollo requiere DEBUG=True explícito.")
SECRET_KEY = _config("SECRET_KEY")
ALLOWED_HOSTS = [h.strip() for h in _config("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",")]
DATABASES = base_postgres(_config)
REQUIRE_ADMIN_OTP = False
REQUIRE_ANTIVIRUS = False
CLAMAV_HOST = _config("CLAMAV_HOST", default="")
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
