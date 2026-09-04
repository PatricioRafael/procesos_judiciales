from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from usuarios.models import Perfil

CLAVE = "clave-de-prueba-123"


class GestionUsuariosPermisosTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.administrador = User.objects.create_superuser("admin_sistema", password=CLAVE)
        cls.admin_juridico = User.objects.create_user("admin_juridico", password=CLAVE)
        cls.admin_juridico.perfil.rol = Perfil.Rol.ADMIN
        cls.admin_juridico.perfil.save()

    def test_admin_juridico_no_puede_gestionar_usuarios(self):
        self.client.login(username="admin_juridico", password=CLAVE)
        resp = self.client.get(reverse("usuarios:lista"))
        self.assertEqual(resp.status_code, 403)

    def test_administrador_si_puede_gestionar_usuarios(self):
        self.client.login(username="admin_sistema", password=CLAVE)
        resp = self.client.get(reverse("usuarios:lista"))
        self.assertEqual(resp.status_code, 200)

    def test_administrador_ve_nombre_de_usuario_en_lista(self):
        self.client.login(username="admin_sistema", password=CLAVE)
        resp = self.client.get(reverse("usuarios:lista"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "admin_juridico")
        self.assertContains(resp, "admin_sistema")

    def test_administrador_puede_editar_nombre_de_usuario(self):
        self.client.login(username="admin_sistema", password=CLAVE)
        url = reverse("usuarios:editar", args=[self.admin_juridico.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'value="admin_juridico"')

        post_data = {
            "username": "nuevo_nombre_juridico",
            "first_name": "Pedro",
            "last_name": "Perez",
            "email": "pedro@test.com",
            "rol": Perfil.Rol.ADMIN,
            "is_active": True,
        }
        resp = self.client.post(url, post_data)
        self.assertEqual(resp.status_code, 302)

        self.admin_juridico.refresh_from_db()
        self.assertEqual(self.admin_juridico.username, "nuevo_nombre_juridico")
        self.assertEqual(self.admin_juridico.first_name, "Pedro")

    def test_editar_nombre_de_usuario_duplicado_es_rechazado(self):
        self.client.login(username="admin_sistema", password=CLAVE)
        otro_usuario = User.objects.create_user("otro_usuario", password=CLAVE)

        url = reverse("usuarios:editar", args=[self.admin_juridico.pk])
        post_data = {
            "username": "otro_usuario",  
            "first_name": "Pedro",
            "last_name": "Perez",
            "email": "pedro@test.com",
            "rol": Perfil.Rol.ADMIN,
            "is_active": True,
        }
        resp = self.client.post(url, post_data)
        self.assertEqual(resp.status_code, 200)
        self.assertFormError(resp.context["form"], "username", "Ya existe otro usuario con ese nombre de usuario.")

        self.admin_juridico.refresh_from_db()
        self.assertEqual(self.admin_juridico.username, "admin_juridico")

    def test_editar_usuario_conservando_mismo_username_es_valido(self):
        self.client.login(username="admin_sistema", password=CLAVE)
        url = reverse("usuarios:editar", args=[self.admin_juridico.pk])
        post_data = {
            "username": "admin_juridico",
            "first_name": "Nombre Modificado",
            "last_name": "Perez",
            "email": "pedro@test.com",
            "rol": Perfil.Rol.ADMIN,
            "is_active": True,
        }
        resp = self.client.post(url, post_data)
        self.assertEqual(resp.status_code, 302)

        self.admin_juridico.refresh_from_db()
        self.assertEqual(self.admin_juridico.username, "admin_juridico")
        self.assertEqual(self.admin_juridico.first_name, "Nombre Modificado")

    def test_administrador_no_puede_desactivar_su_propia_cuenta(self):
        self.client.login(username="admin_sistema", password=CLAVE)
        url = reverse("usuarios:toggle_activo", args=[self.administrador.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 302)
        self.administrador.refresh_from_db()
        self.assertTrue(self.administrador.is_active)
