from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from io import BytesIO
import json
from threading import Barrier
from unittest import skipUnless

from django.contrib.auth.models import User
from django.db import IntegrityError, connection, connections, transaction
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from openpyxl import load_workbook

from catalogos.models import Categoria, EstadoProceso, Juzgado, Parte, TipoProceso
from catalogos.utils import obtener_o_crear_parte
from common.permisos_pg import MATRIZ
from procesos.context_processors import notificaciones
from procesos.models import AccionFutura, DocumentoProceso, Evento, Proceso, ProcesoParte
from procesos.services.integridad import siguiente_correlativo
from procesos.views import _filtrar_procesos


class IntegridadConsultasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("abogado_pagos")
        cls.categoria = Categoria.objects.create(nombre="Civil")
        cls.estado = EstadoProceso.objects.create(nombre="Trámite")
        cls.juzgado = Juzgado.objects.create(nombre="JUZGADO CIVIL")
        cls.procesos = Proceso.objects.bulk_create([
            Proceso(categoria=cls.categoria, estado_actual=cls.estado, juzgado=cls.juzgado,
                    abogado_responsable=cls.user, nro_correlativo=str(i)) for i in range(1, 26)
        ])
        partes = [Parte.objects.create(nombre=nombre) for nombre in ("=ORIGINAL", "Pasiva")]
        ProcesoParte.objects.bulk_create([
            ProcesoParte(proceso=p, parte=parte, rol=rol)
            for p in cls.procesos for parte, rol in zip(partes, ["ACTIVA", "PASIVA"])
        ])

    def test_matriz_incluye_tablas_del_proyecto(self):
        self.assertEqual(set(connection.introspection.table_names()), set(MATRIZ))

    def test_consultas_constantes_para_25_expedientes(self):
        request = RequestFactory().get("/procesos/")
        request.user = self.user
        # Comparar las mismas filas y columnas con y sin precarga.
        qs = _filtrar_procesos(request)[:25]
        with CaptureQueriesContext(connection) as antes:
            original = [(p.partes_activas.first().parte.nombre, p.partes_pasivas.first().parte.nombre)
                        for p in qs.prefetch_related(None)]
        with CaptureQueriesContext(connection) as despues:
            nuevo = [(p.primera_activa.parte.nombre, p.primera_pasiva.parte.nombre) for p in qs]
        self.assertEqual(original, nuevo)
        self.assertEqual(len(nuevo), 25)
        self.assertEqual(len(despues), 2)
        print(f"Listado de 25 expedientes: {len(antes)} consultas sin precarga, {len(despues)} con precarga.")

    def test_excel_conserva_texto_y_cantidad(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")
        libro = load_workbook(BytesIO(self.client.get("/procesos/exportar/excel/").content))
        self.assertEqual(libro.active.max_row, 26)
        self.assertEqual(libro.active["D2"].value, "=ORIGINAL")
        self.assertEqual(libro.active["D2"].data_type, "s")

    def test_notificaciones_con_totales_y_limite(self):
        request = RequestFactory().get("/")
        request.user = self.user
        hoy = date.today()
        AccionFutura.objects.bulk_create([
            AccionFutura(proceso=p, descripcion="Aviso", fecha_limite=hoy + timedelta(days=3))
            for p in self.procesos
        ])
        Evento.objects.create(proceso=self.procesos[0], fecha=hoy + timedelta(days=4), titulo="Cita")
        resultado = notificaciones(request)
        self.assertEqual(resultado["notificaciones_total"], 26)
        self.assertEqual(resultado["notificaciones_urgentes"], 25)
        self.assertEqual(len(resultado["notificaciones_lista"]), 10)

    def test_catalogos_sin_duplicados_por_mayusculas(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Juzgado.objects.create(nombre="juzgado civil")
        TipoProceso.objects.create(categoria=self.categoria, nombre="Ordinario")
        with self.assertRaises(IntegrityError), transaction.atomic():
            TipoProceso.objects.create(categoria=self.categoria, nombre="ORDINARIO")
        TipoProceso.objects.create(categoria=Categoria.objects.create(nombre="Otro"), nombre="ORDINARIO")

    def test_catalogo_api_responde_error_de_validacion(self):
        self.user.perfil.rol = "ADMIN"
        self.user.perfil.save()
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")
        resp = self.client.post("/api/juzgados/", {"nombre": "juzgado civil"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("nombre", resp.json())

    def test_restricciones_documentos_y_roles(self):
        proceso = self.procesos[0]
        for valores in (dict(tamanio=-1), dict(estado="indefinido")):
            with self.assertRaises(IntegrityError), transaction.atomic():
                DocumentoProceso.objects.create(proceso=proceso, **valores)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProcesoParte.objects.create(proceso=proceso, parte=Parte.objects.first(), rol="OTRO")


@skipUnless(connection.vendor == "postgresql", "Requiere PostgreSQL")
class IntegracionPostgresTest(TransactionTestCase):
    def test_correlativo_sin_transaccion_rechazado(self):
        with self.assertRaises(transaction.TransactionManagementError):
            siguiente_correlativo(Categoria.objects.create(nombre="Prueba"))

    def test_parte_concurrente(self):
        barrera = Barrier(2)

        def buscar(nombre):
            try:
                barrera.wait(timeout=10)
                return obtener_o_crear_parte(nombre).pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futuros = [pool.submit(buscar, nombre) for nombre in ("Parte A", " PARTE  A ")]
            self.assertEqual(len({f.result(timeout=20) for f in futuros}), 1)
        self.assertEqual(Parte.objects.count(), 1)

    def test_planes_con_datos_sinteticos(self):
        categoria = Categoria.objects.create(nombre="Civil")
        estado = EstadoProceso.objects.create(nombre="Inicial")
        juzgado = Juzgado.objects.create(nombre="Civil")
        abogado = User.objects.create_user("ejemplo")
        procesos = Proceso.objects.bulk_create([
            Proceso(categoria=categoria, estado_actual=estado, juzgado=juzgado,
                    nro_correlativo=str(i), abogado_responsable=abogado if i % 10 == 0 else None)
            for i in range(10000)
        ], batch_size=500)
        AccionFutura.objects.bulk_create([
            AccionFutura(proceso=p, completada=i % 5 != 0, descripcion="Ejemplo",
                         fecha_limite=date.today() + timedelta(days=i % 365))
            for i, p in enumerate(procesos)
        ], batch_size=500)
        Evento.objects.bulk_create([
            Evento(proceso=p, fecha=date.today() + timedelta(days=i % 365), titulo="Ejemplo")
            for i, p in enumerate(procesos)
        ], batch_size=500)
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE procesos_proceso, procesos_accionfutura, procesos_evento")
        consultas = {
            "global": Proceso.objects.order_by("-actualizado_en", "-pk")[:25],
            "abogado": Proceso.objects.filter(abogado_responsable=abogado).order_by("-actualizado_en", "-pk")[:25],
            "pendientes": AccionFutura.objects.filter(completada=False).order_by("fecha_limite", "pk")[:10],
            "agenda": Evento.objects.filter(fecha__gte=date.today()).order_by("fecha", "hora")[:5],
        }
        for nombre, qs in consultas.items():
            plan = json.loads(qs.explain(format="json", analyze=True, buffers=True))[0]["Plan"]
            self.assertGreater(plan["Actual Rows"], 0)
            nodo = plan["Plans"][0]
            print(nombre, nodo["Node Type"], nodo.get("Index Name", "-"), plan["Actual Rows"], flush=True)
