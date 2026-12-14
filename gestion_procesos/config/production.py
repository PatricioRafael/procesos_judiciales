"""Producción solo acepta variables inyectadas. Sin lectura implícita de .env."""
from pathlib import Path
from ipaddress import ip_address
from urllib.parse import urlsplit
import re

from decouple import Config, RepositoryEmpty, UndefinedValueError
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import validate_email

from .base import *  # noqa: F403
from .base import BASE_DIR, STORAGES, base_postgres


_env = Config(RepositoryEmpty())


def config(nombre, **kwargs):
    try:
        archivo = _env(nombre + "_FILE", default="") if nombre in {
            "SECRET_KEY", "DB_PASSWORD", "EMAIL_HOST_PASSWORD"
        } else ""
        if archivo:
            if _env(nombre, default=None) is not None:
                raise ImproperlyConfigured(f"Defina solo una fuente para {nombre}.")
            valor = Path(archivo).read_text(encoding="utf-8").rstrip("\n")
            if "\n" in valor or "\x00" in valor:
                raise ValueError
        else:
            valor = _env(nombre, **kwargs)
    except (OSError, ValueError, UndefinedValueError):
        raise ImproperlyConfigured(f"Revise la variable {nombre}.") from None
    if "default" not in kwargs and not str(valor).strip():
        raise ImproperlyConfigured(f"Falta la variable {nombre}.")
    return valor


def lista(nombre, **kwargs):
    return [item.strip().lower() for item in config(nombre, **kwargs).split(",")]


def host_valido(host):
    try:
        ip = ip_address(host.strip("[]"))
        return host == (f"[{ip}]" if ip.version == 6 else str(ip))
    except ValueError:
        return (len(host) <= 253 and not re.fullmatch(r"[0-9.]+", host)
                and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", parte)
                        for parte in host.split(".")))


def origen_valido(origen):
    try:
        url = urlsplit(origen)
        return (url.scheme == "https" and origen == f"https://{url.netloc}"
                and "@" not in origen and not url.netloc.endswith(":")
                and host_valido(url.netloc.rsplit(":", 1)[0] if url.port is not None else url.netloc)
                and url.port != 0)
    except ValueError:
        return False


DEBUG = config("DEBUG", default=False, cast=bool)
if DEBUG:
    raise ImproperlyConfigured("Producción exige DEBUG=False.")
SECRET_KEY = config("SECRET_KEY")
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 12 or SECRET_KEY.startswith("django-insecure-"):
    raise ImproperlyConfigured("Genere una SECRET_KEY aleatoria exclusiva de producción.")
ALLOWED_HOSTS = lista("ALLOWED_HOSTS")
if not all(map(host_valido, ALLOWED_HOSTS)):
    raise ImproperlyConfigured("ALLOWED_HOSTS requiere nombres o IP sin esquema, comodín ni puerto.")
CSRF_TRUSTED_ORIGINS = lista("CSRF_TRUSTED_ORIGINS") if config("CSRF_TRUSTED_ORIGINS", default="") else []
if not all(map(origen_valido, CSRF_TRUSTED_ORIGINS)):
    raise ImproperlyConfigured("CSRF_TRUSTED_ORIGINS requiere orígenes HTTPS exactos sin rutas.")

DATABASES = base_postgres(config)
_db = DATABASES["default"]
if (_db["USER"].strip().lower() == "postgres" or len(_db["PASSWORD"]) < 20
        or len(set(_db["PASSWORD"])) < 8 or _db["PASSWORD"] == SECRET_KEY):
    raise ImproperlyConfigured("Se requiere un rol dedicado y contraseña independiente robusta.")
if not _db["PORT"].isascii() or not _db["PORT"].isdigit() or not 1 <= int(_db["PORT"]) <= 65535:
    raise ImproperlyConfigured("DB_PORT inválido.")
# No conservar conexiones en ASGI ni en tareas de migración por defecto.
_edad = config("DB_CONN_MAX_AGE", default=0, cast=int)
if not 0 <= _edad <= 300:
    raise ImproperlyConfigured("DB_CONN_MAX_AGE debe estar entre 0 y 300 segundos.")
_ssl = config("DB_SSLMODE", default="verify-full")
if _ssl not in {"verify-full", "disable"}:
    raise ImproperlyConfigured("Use verify-full o disable únicamente en una red privada aislada.")
_opciones = {"connect_timeout": 5, "application_name": "gestion_judicial", "sslmode": _ssl}
if _ssl == "verify-full":
    _ca = config("DB_SSLROOTCERT", default="")
    if _ca:
        _opciones["sslrootcert"] = _ca
_db.update(CONN_MAX_AGE=_edad, CONN_HEALTH_CHECKS=True, OPTIONS=_opciones)
CLAMAV_HOST = config("CLAMAV_HOST")

TRUST_TLS_PROXY = config("TRUST_TLS_PROXY", default=False, cast=bool)
if TRUST_TLS_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = config("HSTS_INCLUDE_SUBDOMAINS", default=False, cast=bool)
SECURE_HSTS_PRELOAD = config("HSTS_PRELOAD", default=False, cast=bool)
if SECURE_HSTS_PRELOAD and not SECURE_HSTS_INCLUDE_SUBDOMAINS:
    raise ImproperlyConfigured("La precarga HSTS requiere incluir subdominios.")

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_NAME = "__Host-sessionid"
CSRF_COOKIE_NAME = "__Host-csrftoken"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_IDLE_TIMEOUT = config("SESSION_IDLE_TIMEOUT", default=1800, cast=int)
if not 300 <= SESSION_IDLE_TIMEOUT <= 28800:
    raise ImproperlyConfigured("SESSION_IDLE_TIMEOUT debe estar entre 300 y 28800 segundos.")
STORAGES = {**STORAGES, "staticfiles": {
    "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
}}
WHITENOISE_ALLOW_ALL_ORIGINS = False

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = config("EMAIL_HOST", default="")
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=True, cast=bool)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="") or EMAIL_HOST_USER
SERVER_EMAIL = DEFAULT_FROM_EMAIL
ADMIN_EMAIL = config("ADMIN_EMAIL", default="")
ADMINS = [("Administrador del sistema", ADMIN_EMAIL)] if ADMIN_EMAIL else []
MANAGERS = ADMINS
if ADMIN_EMAIL:
    try:
        validate_email(ADMIN_EMAIL)
        validate_email(SERVER_EMAIL)
    except ValidationError:
        raise ImproperlyConfigured("Revise el destinatario y el remitente de alertas.") from None
    if not EMAIL_HOST or not EMAIL_USE_TLS or not 1 <= EMAIL_PORT <= 65535:
        raise ImproperlyConfigured("Las alertas requieren SMTP con STARTTLS y puerto válido.")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"seguro": {"()": "gestion_procesos.seguridad.FormatoSeguro"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "seguro"},
        "file": {"class": "logging.handlers.RotatingFileHandler", "filename": BASE_DIR / "logs" / "django.log",
                 "delay": True, "maxBytes": 5242880, "backupCount": 5, "level": "WARNING", "formatter": "seguro"},
        "alerta": {"class": "gestion_procesos.seguridad.AlertaSegura", "level": "ERROR", "formatter": "seguro"},
    },
    "root": {"handlers": ["console", "file"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": ["console", "file", "alerta"], "level": "WARNING", "propagate": False},
        "django.server": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
