from datetime import timedelta
from secrets import token_urlsafe

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import EstadoAcceso, Perfil, RegistroAuditoria


class AccesoInstitucionalTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser("tecnico", password=token_urlsafe(24))
        cls.abogado = User.objects.create_user("letrado", password=token_urlsafe(24))

    def setUp(self):
        self.client.force_login(self.root)
        self.clave = token_urlsafe(24)

    def temporal(self):
        url = reverse("usuarios:resetear_password", args=[self.abogado.pk])
        self.assertEqual(self.client.post(url, {"password": self.clave}).status_code, 302)
        c = Client()
        self.assertEqual(c.post("/login/", {
            "username": self.abogado.username, "password": self.clave,
        }).status_code, 302)
        return c

    def test_recuperacion_asistida(self):
        c = self.temporal()
        self.assertRedirects(c.get("/procesos/"), "/cambiar-clave/")
        self.assertEqual(c.get("/api/procesos/").status_code, 403)
        self.assertEqual(c.post("/cambiar-clave/", {
            "old_password": self.clave, "new_password1": self.clave, "new_password2": self.clave,
        }).status_code, 200)
        nueva = token_urlsafe(24)
        self.assertRedirects(c.post("/cambiar-clave/", {
            "old_password": self.clave, "new_password1": nueva, "new_password2": nueva,
        }), "/login/")
        self.assertNotIn("_auth_user_id", c.session)
        self.assertFalse(c.login(username="letrado", password=self.clave))
        self.assertTrue(c.login(username="letrado", password=nueva))
        self.assertEqual(c.get("/api/procesos/").status_code, 200)
        eventos = RegistroAuditoria.objects.filter(accion="Credencial temporal emitida")
        self.assertTrue(eventos.exists())
        self.assertNotIn(self.clave, str(list(eventos.values())))

    def test_caducidad_antes_y_despues_de_ingresar(self):
        c = self.temporal()
        EstadoAcceso.objects.filter(usuario=self.abogado).update(
            clave_temporal_hasta=timezone.now() - timedelta(seconds=1))
        self.assertRedirects(c.get("/cambiar-clave/"), "/login/")
        self.assertEqual(c.post("/login/", {
            "username": "letrado", "password": self.clave,
        }).status_code, 200)
        self.assertNotIn("_auth_user_id", c.session)

    def test_no_recupera_sesion_tras_reactivacion(self):
        c = Client()
        c.force_login(self.abogado)
        url = reverse("usuarios:toggle_activo", args=[self.abogado.pk])
        for _ in range(2):
            self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(c.get("/api/procesos/").status_code, 403)
        self.assertNotIn("_auth_user_id", c.session)

    def test_cambio_de_rol_revoca_sesion(self):
        c = Client()
        c.force_login(self.abogado)
        self.abogado.perfil.rol = Perfil.Rol.ADMIN
        self.abogado.perfil.save()
        self.assertRedirects(c.get("/usuarios/"), "/login/")
        self.assertNotIn("_auth_user_id", c.session)

    def test_administrador_juridico_sin_panel_tecnico(self):
        datos = dict(username="juridico", first_name="Ana", last_name="Paz",
                     password=self.clave, rol=Perfil.Rol.ADMIN)
        self.assertEqual(self.client.post(reverse("usuarios:crear"), datos).status_code, 302)
        user = User.objects.get(username="juridico")
        self.assertFalse(user.is_staff)
        self.assertIsNotNone(EstadoAcceso.objects.get(usuario=user).clave_temporal_hasta)
        # Cuenta anterior con staff residual, una vez cambiada la contraseña.
        EstadoAcceso.objects.filter(usuario=user).update(clave_temporal_hasta=None)
        user.is_staff = True
        user.save()
        c = Client()
        c.post("/admin/login/", {"username": user.username, "password": self.clave})
        self.assertNotIn("_auth_user_id", c.session)
        c.force_login(user)
        for path in ["/admin/", "/admin/auth/user/", "/usuarios/", "/usuarios/auditoria/"]:
            self.assertEqual(c.get(path).status_code, 403)
        self.assertEqual(c.get("/api/procesos/").status_code, 200)

    def test_no_autodesactivacion_edicion(self):
        url = reverse("usuarios:editar", args=[self.root.pk])
        r = self.client.post(url, dict(username=self.root.username, first_name="Ana",
                                       last_name="Paz", rol=Perfil.Rol.ADMIN))
        self.assertEqual(r.status_code, 200)
        self.root.refresh_from_db()
        self.assertTrue(self.root.is_active)

    @override_settings(REQUIRE_ADMIN_OTP=True)
    def test_segundo_factor_expira(self):
        c = Client()
        c.force_login(self.root)
        session = c.session
        self.assertTrue(session.get_expire_at_browser_close())
        session["inicio_acceso"] -= 301
        session.save()
        self.assertRedirects(c.get("/verificar/"), "/login/")
        self.assertNotIn("_auth_user_id", c.session)

    def test_csrf_y_cierre(self):
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.abogado)
        self.assertEqual(c.post("/cambiar-clave/", {}).status_code, 403)
        self.assertEqual(c.get("/logout/").status_code, 405)
        self.assertEqual(c.post("/logout/").status_code, 403)

    @override_settings(REQUIRE_ADMIN_OTP=True)
    def test_otp_antes_de_cambiar_temporal(self):
        from django_otp.oath import totp
        from django_otp.plugins.otp_totp.models import TOTPDevice

        admin_otp = TOTPDevice.objects.create(user=self.root, name="Técnico")
        admin_token = str(totp(admin_otp.bin_key)).zfill(6)
        self.assertEqual(self.client.post("/verificar/", {"token": admin_token}).status_code, 302)
        self.abogado.perfil.rol = Perfil.Rol.ADMIN
        self.abogado.perfil.save()
        dispositivo = TOTPDevice.objects.create(user=self.abogado, name="Ensayo")
        c = self.temporal()
        self.assertRedirects(c.get("/cambiar-clave/"), "/verificar/")
        self.assertEqual(c.get("/api/procesos/").status_code, 403)
        token = str(totp(dispositivo.bin_key)).zfill(6)
        self.assertEqual(c.post("/verificar/", {"token": token}).status_code, 302)
        self.assertRedirects(c.get("/procesos/"), "/cambiar-clave/")
        self.assertEqual(c.get("/api/procesos/").status_code, 403)

    def test_cambio_voluntario_cierra_otras_sesiones(self):
        self.abogado.set_password(self.clave)
        self.abogado.save()
        primero, segundo = Client(), Client()
        for c in (primero, segundo):
            c.force_login(self.abogado)
        nueva = token_urlsafe(24)
        self.assertRedirects(primero.post("/cambiar-clave/", {
            "old_password": self.clave, "new_password1": nueva, "new_password2": nueva,
        }), "/login/")
        self.assertEqual(segundo.get("/api/procesos/").status_code, 403)
        self.assertNotIn("_auth_user_id", segundo.session)
