"""Solo para pruebas desechables. Nunca conecta a la base del entorno."""
import os
import secrets
import tempfile

os.environ.update(DEBUG="True", SECRET_KEY=secrets.token_urlsafe(64), CLAMAV_HOST="",
                  DB_NAME="test", DB_USER="test", DB_PASSWORD="test", DB_HOST="localhost",
                  DB_PORT="5432", ALLOWED_HOSTS="testserver,localhost")
from .settings import *  # noqa: E402,F403

_temporal = tempfile.TemporaryDirectory(prefix="judicial-tests-")
MEDIA_ROOT = _temporal.name
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
LOGGING = {}
# Los ensayos HTTP de bloqueo activan Axes. Client.login() no envía request.
AXES_ENABLED = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
