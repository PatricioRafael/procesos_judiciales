from datetime import date
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from procesos.models import AccionFutura, Evento, HistorialEstado, Proceso, ProcesoParte

from .management.commands.seed_catalogos import CATEGORIAS, ESTADOS
from .models import Categoria, EstadoProceso, Juzgado, Parte, TipoProceso


class CatalogosHTTP(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("supervisor"))

    def test_slug_inexistente(self):
        for vista, args in [("lista", []), ("crear", []), ("editar", [1])]:
            url = reverse("catalogos:" + vista, args=["inexistente", *args])
            self.assertEqual(self.client.get(url).status_code, 404)
            if vista != "lista":
                self.assertEqual(self.client.post(url).status_code, 404)

    def test_categoria_invalida(self):
        for valor in ("inexistente", "", "999999"):
            r = self.client.post("/catalogos/tipos-proceso/nuevo/", {"categoria": valor, "nombre": "Civil"})
            self.assertEqual(r.status_code, 200)
            self.assertIn("categoria", r.context["form"].errors)
        self.assertFalse(TipoProceso.objects.exists())

    def test_alta_edicion_y_duplicado(self):
        categoria = Categoria.objects.create(nombre="Comercial")
        for slug, modelo, extra in [
            ("tipos-proceso", TipoProceso, {"categoria": categoria.pk}),
            ("juzgados", Juzgado, {"tipo": "SALA"}),
            ("partes", Parte, {"tipo_persona": "NATURAL"}),
        ]:
            with self.subTest(slug=slug):
                url = reverse("catalogos:crear", args=[slug])
                self.assertEqual(self.client.get(url).status_code, 200)
                datos = {"nombre": "  ensayo  uno ", **extra}
                self.assertRedirects(self.client.post(url, datos), reverse("catalogos:lista", args=[slug]))
                obj = modelo.objects.get(nombre="ENSAYO UNO")
                editar = reverse("catalogos:editar", args=[slug, obj.pk])
                self.assertEqual(self.client.get(editar).status_code, 200)
                self.assertEqual(self.client.post(editar, datos).status_code, 302)
                existente = modelo.objects.create(nombre="OTRO", **({"categoria": categoria} if modelo == TipoProceso else {}))
                datos["nombre"] = existente.nombre.lower()
                for accion in (editar, url):
                    r = self.client.post(accion, datos)
                    self.assertEqual(r.status_code, 200)
                    self.assertIn("nombre", r.context["form"].errors)
                obj.refresh_from_db()
                self.assertEqual(obj.nombre, "ENSAYO UNO")

    def test_abogado_no_modifica(self):
        self.client.force_login(User.objects.create_user("abogado"))
        cat = Categoria.objects.create(nombre="Original")
        for url in ("/catalogos/categorias/nuevo/", f"/catalogos/categorias/{cat.pk}/editar/"):
            self.assertEqual(self.client.post(url, {"nombre": "Cambio", "orden": 1}).status_code, 403)
        self.assertEqual(Categoria.objects.get().nombre, "Original")


class ComandosCatalogos(TestCase):
    def ejecutar(self, comando, **kwargs):
        call_command(comando, stdout=StringIO(), **kwargs)

    def test_semilla_repetible(self):
        for _ in range(2):
            self.ejecutar("seed_catalogos")
            self.assertEqual(Categoria.objects.count(), len(CATEGORIAS))
            self.assertEqual(EstadoProceso.objects.count(), len(ESTADOS))

    def test_reclasificar_simulacion_y_aplicacion(self):
        parte = Parte.objects.create(nombre="Empresa de ensayo")
        self.ejecutar("reclasificar_partes", dry_run=True)
        parte.refresh_from_db()
        self.assertEqual(parte.tipo_persona, "NATURAL")
        self.ejecutar("reclasificar_partes")
        parte.refresh_from_db()
        self.assertEqual(parte.tipo_persona, "JURIDICA")

    def test_normalizar_simulacion_aplicacion_e_idempotencia(self):
        cat = Categoria.objects.create(nombre="Civil")
        estado = EstadoProceso.objects.create(nombre="Inicial")
        tipo = TipoProceso.objects.create(categoria=cat, nombre="Ordinario")
        juzgado = Juzgado.objects.create(nombre="Primero")
        p = Proceso.objects.create(categoria=cat, estado_actual=estado, juzgado=juzgado,
                                   tipo_proceso=tipo, nro_correlativo="1", nurej="abc")
        evento = Evento.objects.create(proceso=p, titulo="  cita ", descripcion=" nota ", fecha=date.today())
        tarea = AccionFutura.objects.create(proceso=p, descripcion=" tarea ")
        historial = HistorialEstado.objects.create(proceso=p, estado_nuevo=estado, observacion=" nota ")
        for nombre in ["Parte uno", "parte  uno"]:
            ProcesoParte.objects.create(proceso=p, parte=Parte.objects.create(nombre=nombre), rol="ACTIVA")
        self.ejecutar("normalizar_todo", dry_run=True)
        self.assertEqual(Parte.objects.count(), 2)
        verificaciones = [(cat, "nombre", "CIVIL"), (tipo, "nombre", "ORDINARIO"),
                                     (juzgado, "nombre", "PRIMERO"), (p, "nurej", "ABC"),
                                     (evento, "titulo", "CITA"), (evento, "descripcion", "NOTA"),
                                     (tarea, "descripcion", "TAREA"), (historial, "observacion", "NOTA")]
        for obj, campo, _ in verificaciones:
            self.assertEqual(getattr(type(obj).objects.get(pk=obj.pk), campo), getattr(obj, campo))
        for _ in range(2):
            self.ejecutar("normalizar_todo")
            self.assertEqual(ProcesoParte.objects.count(), 1)
            self.assertEqual(Parte.objects.get().nombre, "PARTE UNO")
            for obj, campo, esperado in verificaciones:
                obj.refresh_from_db()
                self.assertEqual(getattr(obj, campo), esperado)

    def test_rollback_ante_fallo(self):
        cat = Categoria.objects.create(nombre="Civil")
        with patch("catalogos.management.commands.normalizar_todo.Command._procesos", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.ejecutar("normalizar_todo")
        cat.refresh_from_db()
        self.assertEqual(cat.nombre, "Civil")
