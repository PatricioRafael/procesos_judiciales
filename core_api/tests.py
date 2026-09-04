from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from catalogos.models import Categoria, EstadoProceso, Juzgado
from procesos.models import Proceso
from usuarios.models import Perfil

CLAVE = "clave-de-prueba-api"


class CoreAPITestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.categoria = Categoria.objects.create(nombre="Civil", orden=1)
        cls.juzgado = Juzgado.objects.create(nombre="Juzgado 1 Civil")
        cls.estado = EstadoProceso.objects.create(nombre="En trámite", orden=1)

        cls.admin = User.objects.create_user("admin_api", password=CLAVE)
        cls.admin.perfil.rol = Perfil.Rol.ADMIN
        cls.admin.perfil.save()

        cls.abogado = User.objects.create_user("abogado_api", password=CLAVE)
        cls.abogado.perfil.rol = Perfil.Rol.ABOGADO
        cls.abogado.perfil.save()

        cls.proceso = Proceso.objects.create(
            nro_correlativo="1",
            categoria=cls.categoria,
            juzgado=cls.juzgado,
            estado_actual=cls.estado,
            abogado_responsable=cls.abogado,
        )

    def setUp(self):
        self.client = APIClient()

    def test_anonimo_denegado(self):
        resp = self.client.get("/api/procesos/")
        self.assertEqual(resp.status_code, 403)

    def test_abogado_lista_procesos(self):
        self.client.login(username="abogado_api", password=CLAVE)
        resp = self.client.get("/api/procesos/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("results", data)
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["nro_correlativo"], "1")

    def test_detalle_proceso(self):
        self.client.login(username="abogado_api", password=CLAVE)
        resp = self.client.get(f"/api/procesos/{self.proceso.pk}/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["id"], self.proceso.pk)
        self.assertEqual(data["categoria"], self.categoria.pk)

    def test_categorias_endpoint(self):
        self.client.login(username="admin_api", password=CLAVE)
        resp = self.client.get("/api/categorias/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(len(data["results"]) >= 1)
