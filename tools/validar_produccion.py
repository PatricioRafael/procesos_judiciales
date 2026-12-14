"""Validación en proceso separado, exclusiva del clúster efímero de pruebas_pg."""
import os
from pathlib import Path
import secrets
import subprocess
import sys


def ejecutar(directorio, puerto, clave):
    raiz = directorio / "produccion"
    raiz.mkdir(mode=0o700)
    (raiz / "secret").write_text(secrets.token_urlsafe(64), encoding="ascii")
    (raiz / "db").write_text(clave, encoding="ascii")
    (raiz / "smtp").touch()
    entorno = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "TEMP", "TMP", "PATH", "PYTHONPATH", "HOME", "USERPROFILE", "LANG",
    }}
    entorno.update(
        PYTHONUTF8="1", DJANGO_SETTINGS_MODULE="gestion_procesos.config.production",
        DEBUG="False", SECRET_KEY_FILE=str(raiz / "secret"), ALLOWED_HOSTS="judicial.example.org",
        DB_NAME="postgres", DB_PORT=str(puerto), DB_HOST="127.0.0.1", DB_SSLMODE="disable",
        DB_USER="judicial_app", DB_PASSWORD_FILE=str(raiz / "db"), DB_CONN_MAX_AGE="60",
        EMAIL_HOST_PASSWORD_FILE=str(raiz / "smtp"), TRUST_TLS_PROXY="True", CLAMAV_HOST="antivirus",
    )
    subprocess.run([sys.executable, "-B", "-c",
                    "from tools.validar_produccion import _validar; _validar()"],
                   cwd=Path(__file__).resolve().parents[1], env=entorno, check=True, timeout=180)
    entorno.update(DJANGO_SETTINGS_MODULE="gestion_procesos.settings")
    subprocess.run([sys.executable, "-B", "-c",
                    "from tools.validar_produccion import _http_local; _http_local()"],
                   cwd=Path(__file__).resolve().parents[1], env=entorno, check=True, timeout=180)


def exigir(valor, control):
    if not valor:
        raise RuntimeError("Fallo de validación: " + control)


def _validar():
    import django
    from django.conf import settings
    from django.core import checks
    from django.core.management import call_command

    raiz = Path(os.environ["SECRET_KEY_FILE"]).parent
    settings.STATIC_ROOT = raiz / "static"
    settings.MEDIA_ROOT = raiz / "media"
    settings.LOGGING["handlers"]["file"]["filename"] = raiz / "django.log"
    django.setup()
    from django.contrib.auth.models import User
    from django.test import Client

    call_command("check", deploy=True)
    avisos = {c.id for c in checks.run_checks(include_deployment_checks=True) if c.level >= checks.WARNING}
    exigir(avisos <= {"security.W005", "security.W021"}, "advertencias de despliegue inesperadas")
    call_command("verificar_rol")
    call_command("migrate", check_unapplied=True, interactive=False, verbosity=0)
    call_command("collectstatic", interactive=False, verbosity=0)
    exigir((settings.STATIC_ROOT / "staticfiles.json").is_file(), "manifiesto WhiteNoise")
    host = "judicial.example.org"
    cliente = Client(enforce_csrf_checks=True, HTTP_HOST=host)
    exigir(cliente.get("/login/").status_code == 301, "redirección HTTPS")
    cliente.defaults.update(HTTP_X_FORWARDED_PROTO="https", HTTP_ORIGIN="https://" + host)
    exigir(cliente.get("/login/", HTTP_HOST="rechazado.invalid").status_code == 400, "host inválido")
    login = cliente.get("/login/")
    exigir(login.status_code == 200, "formulario de ingreso")
    for cabecera, valor in [
        ("Strict-Transport-Security", "max-age=31536000"), ("X-Frame-Options", "DENY"),
        ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store"),
        ("Content-Security-Policy", "frame-ancestors 'none'"),
    ]:
        exigir(valor in login.get(cabecera, ""), cabecera)
    exigir(cliente.get("/static/admin/css/base.css").status_code == 200, "CSS WhiteNoise")
    exigir(cliente.get("/media/privado.pdf").status_code == 404, "medios privados")
    exigir(cliente.get("/api/procesos/").status_code == 403, "API anónima")
    _sesion(cliente, User, settings)
    print("Producción temporal: rol, migraciones, estáticos, cabeceras y sesión con contraseña verificados.")


def _http_local():
    import django
    from django.conf import settings
    from django.core.management import call_command

    raiz = Path(os.environ["SECRET_KEY_FILE"]).parent
    settings.STATIC_ROOT = raiz / "static_http"
    settings.MEDIA_ROOT = raiz / "media_http"
    django.setup()
    from django.contrib.auth.models import User
    from django.test import Client

    call_command("verificar_rol")
    call_command("collectstatic", interactive=False, verbosity=0)
    cliente = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1:8000",
                     HTTP_ORIGIN="http://127.0.0.1:8000")
    login = cliente.get("/login/")
    exigir(login.status_code == 200 and not login.has_header("Strict-Transport-Security"), "HTTP local")
    exigir(not settings.DEBUG and not settings.TRUST_TLS_PROXY, "configuración local")
    exigir(not settings.REQUIRE_ANTIVIRUS and not settings.CLAMAV_HOST, "sin ClamAV")
    exigir(cliente.get("/static/admin/css/base.css").status_code == 200, "CSS local")
    exigir(cliente.get("/media/privado.pdf").status_code == 404, "medios privados")
    _sesion(cliente, User, settings, seguro=False)
    print("HTTP local: inicio, CSRF, cookies, estáticos, panel, API y cierre verificados.", flush=True)


def _sesion(cliente, modelo, settings, seguro=True):
    clave = secrets.token_urlsafe(32)
    user = modelo.objects.create_superuser("ensayo_despliegue" if seguro else "ensayo_http", password=clave)

    def enviar(ruta, **datos):
        return cliente.post(ruta, datos, HTTP_X_CSRFTOKEN=cliente.cookies[settings.CSRF_COOKIE_NAME].value)

    exigir(cliente.post("/login/", {}).status_code == 403, "CSRF")
    exigir(enviar("/login/", username=user.username, password=clave).status_code == 302, "ingreso")
    for nombre in (settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME):
        cookie = cliente.cookies[nombre]
        exigir(nombre.startswith("__Host-") == seguro and bool(cookie["secure"]) == seguro and cookie["httponly"]
               and cookie["path"] == "/" and not cookie["domain"] and cookie["samesite"] == "Lax", nombre)
    exigir(cliente.get("/api/procesos/").status_code == 200, "API verificada")
    exigir(cliente.get("/procesos/dashboard/").status_code == 200, "panel")
    exigir(enviar("/logout/").status_code == 302, "cierre")
    exigir(cliente.get("/api/procesos/").status_code == 403, "sesión cerrada")
