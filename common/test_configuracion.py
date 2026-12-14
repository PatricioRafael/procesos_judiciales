import logging
import os
import re
import runpy
import secrets
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings

from gestion_procesos.seguridad import AlertaSegura, FormatoSeguro


def produccion(**overrides):
    env = dict(
        DEBUG="False", SECRET_KEY=secrets.token_urlsafe(64), ALLOWED_HOSTS="judicial.example.org",
        DB_USER="judicial_app", DB_PASSWORD=secrets.token_urlsafe(40), DB_NAME="pruebas",
        DB_PORT="5432", DB_HOST="db", CLAMAV_HOST="antivirus",
    )
    env.update(overrides)
    env = {k: v for k, v in env.items() if v is not None}
    with patch.dict(os.environ, env, clear=True):
        return runpy.run_module("gestion_procesos.config.production")


class ConfiguracionTest(SimpleTestCase):
    def test_archivos_compose(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "secreto"
            clave = secrets.token_urlsafe(64)
            ruta.write_bytes((clave + "\n").encode())
            db = produccion(DB_PASSWORD=None, DB_PASSWORD_FILE=str(ruta))
            self.assertEqual(db["DATABASES"]["default"]["PASSWORD"], clave)
            self.assertEqual(produccion(SECRET_KEY=None, SECRET_KEY_FILE=str(ruta))["SECRET_KEY"], clave)
            ruta.write_bytes(b"")
            self.assertEqual(produccion(EMAIL_HOST_PASSWORD_FILE=str(ruta))["EMAIL_HOST_PASSWORD"], "")

    def test_secreto_ambiguo_ausente_o_invalido(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "clave"
            with self.assertRaises(ImproperlyConfigured):
                produccion(DB_PASSWORD=None, DB_PASSWORD_FILE=str(ruta))
            ruta.write_text(secrets.token_urlsafe(40))
            with self.assertRaises(ImproperlyConfigured):
                produccion(DB_PASSWORD_FILE=str(ruta))
            for valor in [b"", b"abc", b"a" * 30 + b"\nsegunda linea", b"\xff"]:
                ruta.write_bytes(valor)
                with self.assertRaises(ImproperlyConfigured):
                    produccion(DB_PASSWORD=None, DB_PASSWORD_FILE=str(ruta))

    def test_produccion_rechaza_incompletos_y_valores_inseguros(self):
        casos = {
            "DEBUG": ["True", "invalido"], "SECRET_KEY": ["", "corta", "x" * 64],
            "DB_USER": ["postgres", " "], "DB_PASSWORD": ["123", "a" * 40],
            "DB_CONN_MAX_AGE": ["-1", "301", "larga"], "DB_SSLMODE": ["prefer", "allow"],
            "DB_HOST": [""], "DB_NAME": [""], "DB_PORT": ["0", "65536", "xyz"],
            "ALLOWED_HOSTS": ["*", ".dominio.org", "https://ejemplo.org", "host:80", "", "a,,b"],
            "CSRF_TRUSTED_ORIGINS": ["http://a.org", "https://*.org", "https://a.org/",
                                     "https://a.org:0", "https://usuario@ejemplo.org", "https://a.org?x"],
            "CLAMAV_HOST": [""], "HSTS_PRELOAD": ["true"], "SESSION_IDLE_TIMEOUT": ["0", "-1"],
            "ADMIN_EMAIL": ["incorrecto", "admin@example.org"],
        }
        for clave, valores in casos.items():
            for valor in valores:
                with self.subTest(clave=clave, valor=valor), self.assertRaises(ImproperlyConfigured):
                    produccion(**{clave: valor})

    def test_produccion_no_hereda_env_local(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ImproperlyConfigured):
            runpy.run_module("gestion_procesos.config.production")

    def test_conexiones_postgres(self):
        db = produccion()["DATABASES"]["default"]
        self.assertEqual(db["CONN_MAX_AGE"], 0)
        self.assertTrue(db["CONN_HEALTH_CHECKS"])
        self.assertEqual(db["OPTIONS"]["sslmode"], "verify-full")
        self.assertEqual(db["OPTIONS"]["connect_timeout"], 5)
        local = produccion(DB_SSLMODE="disable", DB_CONN_MAX_AGE="60")["DATABASES"]["default"]
        self.assertEqual(local["CONN_MAX_AGE"], 60)
        self.assertEqual(local["OPTIONS"]["sslmode"], "disable")

    def test_origenes_y_proxy_son_explicitos(self):
        config = produccion()
        self.assertNotIn("SECURE_PROXY_SSL_HEADER", config)
        self.assertEqual(config["CSRF_TRUSTED_ORIGINS"], [])
        self.assertTrue(config["REQUIRE_ADMIN_OTP"] and config["REQUIRE_ANTIVIRUS"])
        otro = produccion(TRUST_TLS_PROXY="true", ALLOWED_HOSTS="a.org, b.org",
                          CSRF_TRUSTED_ORIGINS="https://a.org, https://b.org:8443",
                          HSTS_INCLUDE_SUBDOMAINS="true", HSTS_PRELOAD="true")
        self.assertEqual(otro["ALLOWED_HOSTS"], ["a.org", "b.org"])
        self.assertEqual(otro["CSRF_TRUSTED_ORIGINS"], ["https://a.org", "https://b.org:8443"])
        self.assertEqual(otro["SECURE_PROXY_SSL_HEADER"], ("HTTP_X_FORWARDED_PROTO", "https"))

    def test_estaticos_y_media_separados(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.settings(STATIC_ROOT=Path(tmp) / "static", STORAGES=produccion()["STORAGES"]):
                call_command("collectstatic", interactive=False, verbosity=0)
                url = staticfiles_storage.url("img/escudo.png")
                self.assertRegex(url, r"^/static/img/escudo\.[a-f0-9]{12}\.png$")
                cliente = Client()
                respuesta = cliente.get(url)
                try:
                    self.assertEqual(respuesta.status_code, 200)
                    self.assertIn("immutable", respuesta["Cache-Control"])
                finally:
                    respuesta.close()
                self.assertEqual(cliente.get("/media/privado.pdf").status_code, 404)

    @override_settings(ADMINS=[("Responsable", "admin@example.org")])
    def test_alertas_sin_datos_de_peticion(self):
        registro = logging.LogRecord("django.request", logging.ERROR, __file__, 10,
                                     "/procesos/?q=PRIVADO", (), (ValueError, ValueError("SECRETO"), None))
        registro.status_code = 500
        alerta = AlertaSegura()
        alerta.setFormatter(FormatoSeguro())
        alerta.emit(registro)
        self.assertEqual(len(mail.outbox), 1)
        cuerpo = mail.outbox[0].body
        self.assertIn("ValueError", cuerpo)
        self.assertIn("500", cuerpo)
        self.assertNotIn("PRIVADO", cuerpo)
        self.assertNotIn("SECRETO", cuerpo)


class SeguridadHTTPTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("abogado_fase2", password="prueba-aislada")

    def ingresar(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

    def test_nonce_distinto_y_sin_eventos_en_linea(self):
        self.ingresar()
        vistos = set()
        for ruta in ("/procesos/", "/procesos/nuevo/", "/procesos/"):
            resp = self.client.get(ruta)
            self.assertEqual(resp.status_code, 200)
            csp = resp["Content-Security-Policy"]
            self.assertIn("script-src-attr 'none'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
            self.assertNotIn(nonce, vistos)
            vistos.add(nonce)
            html = resp.content.decode()
            scripts = re.findall(r"<script\b[^>]*>", html)
            self.assertTrue(scripts)
            self.assertTrue(all(f'nonce="{nonce}"' in tag for tag in scripts))
            self.assertNotIn("onclick=", html)
            self.assertIn("no-store", resp["Cache-Control"])
            self.assertEqual(resp["X-Frame-Options"], "DENY")

    def test_https_proxy_y_cookie_de_produccion(self):
        config = produccion(TRUST_TLS_PROXY="true")
        claves = ("SECURE_PROXY_SSL_HEADER", "SECURE_SSL_REDIRECT", "SECURE_HSTS_SECONDS",
                  "CSRF_COOKIE_SECURE", "CSRF_COOKIE_NAME", "SESSION_COOKIE_NAME",
                  "SESSION_COOKIE_SECURE", "SESSION_EXPIRE_AT_BROWSER_CLOSE", "ALLOWED_HOSTS")
        with self.settings(**{k: config[k] for k in claves}):
            cliente = Client(HTTP_HOST="judicial.example.org", enforce_csrf_checks=True)
            self.assertEqual(cliente.get("/login/")["Location"], "https://judicial.example.org/login/")
            cabeceras = {"HTTP_X_FORWARDED_PROTO": "https"}
            resp = cliente.get("/login/", **cabeceras)
            self.assertEqual(resp["Strict-Transport-Security"], "max-age=31536000")
            self.assertEqual(resp["Referrer-Policy"], "same-origin")
            self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
            token = resp.cookies["__Host-csrftoken"]
            datos = {"username": self.user.username, "password": "prueba-aislada",
                     "csrfmiddlewaretoken": token.value}
            login = cliente.post("/login/", datos, HTTP_ORIGIN="https://judicial.example.org", **cabeceras)
            self.assertEqual(login.status_code, 302)
            for cookie in (token, login.cookies["__Host-sessionid"]):
                self.assertTrue(cookie["secure"] and cookie["httponly"])
                self.assertEqual(cookie["samesite"], "Lax")
                self.assertEqual(cookie["path"], "/")
                self.assertFalse(cookie["domain"])

    @override_settings(SECURE_SSL_REDIRECT=True)
    def test_proxy_no_confiable(self):
        resp = self.client.get("/login/", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(resp.status_code, 301)

    def test_csrf_y_host(self):
        cliente = Client(enforce_csrf_checks=True)
        self.assertEqual(cliente.get("/login/", HTTP_HOST="ajeno.invalid").status_code, 400)
        token = cliente.get("/login/").cookies[settings.CSRF_COOKIE_NAME].value
        self.assertEqual(cliente.post("/login/", {}).status_code, 403)
        resp = cliente.post("/login/", {"csrfmiddlewaretoken": token}, HTTP_ORIGIN="https://ajeno.invalid")
        self.assertEqual(resp.status_code, 403)

    @override_settings(SESSION_IDLE_TIMEOUT=1800)
    def test_expiracion_por_inactividad(self):
        self.ingresar()
        inicio = self.client.session["ultima_actividad"]
        with patch("gestion_procesos.seguridad.time", return_value=inicio + 1799):
            self.assertEqual(self.client.get("/api/procesos/").status_code, 200)
        with patch("gestion_procesos.seguridad.time", return_value=inicio + 3599):
            self.assertEqual(self.client.get("/api/procesos/").status_code, 403)
            self.assertNotIn("_auth_user_id", self.client.session)
