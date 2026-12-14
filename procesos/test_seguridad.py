from datetime import date
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import totp
from openpyxl import load_workbook

from catalogos.models import Categoria, EstadoProceso, Juzgado, Parte
from procesos.models import (
    AccionFutura, DocumentoProceso, Evento, HistorialEstado, Proceso, ProcesoParte, VersionDocumento,
)
from procesos.services.pdf_service import PDFService, PDFValidationError
from procesos.tests import pdf_prueba
from usuarios.forms import UsuarioCreateForm, ResetearPasswordForm
from usuarios.models import RegistroAuditoria


class SeguridadInstitucional(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = User.objects.create_user("titular", password="Solo-pruebas-419")
        cls.b = User.objects.create_user("otro")
        cls.admin = User.objects.create_superuser("supervisor")
        cls.estado = EstadoProceso.objects.create(nombre="Inicial")
        cls.final = EstadoProceso.objects.create(nombre="Cierre")
        cls.base = dict(categoria=Categoria.objects.create(nombre="Civil"),
                        juzgado=Juzgado.objects.create(nombre="Juzgado"), estado_actual=cls.estado)
        cls.propio = Proceso.objects.create(**cls.base, nro_correlativo="1", abogado_responsable=cls.a)
        cls.otro = Proceso.objects.create(**cls.base, nro_correlativo="4", nurej="PRIVADO",
                                          abogado_responsable=cls.b)
        cls.tarea = AccionFutura.objects.create(proceso=cls.otro, descripcion="RESERVADA", fecha_limite=date.today())
        Evento.objects.create(proceso=cls.otro, titulo="RESERVADO", fecha=date.today())
        ProcesoParte.objects.create(proceso=cls.otro, parte=Parte.objects.create(nombre="Otra parte"), rol="ACTIVA")
        cls.doc = PDFService.procesar_y_guardar_pdf(
            SimpleUploadedFile("privado.pdf", pdf_prueba("Original")), cls.otro, cls.b
        )

    def setUp(self):
        self.client.force_login(self.a, backend="django.contrib.auth.backends.ModelBackend")

    def test_exportaciones_anonimas(self):
        self.client.logout()
        for nombre, args in [("exportar_excel", []), ("exportar_pdf", []), ("exportar_proceso_pdf", [self.otro.pk])]:
            self.assertRedirects(self.client.get(reverse("procesos:" + nombre, args=args)),
                                 "/login/?next=" + reverse("procesos:" + nombre, args=args), fetch_redirect_response=False)

    def test_excel_y_auditoria(self):
        resp = self.client.get(reverse("procesos:exportar_excel"))
        libro = load_workbook(BytesIO(resp.content))
        self.assertEqual(libro.active.max_row, 2)
        self.assertEqual(libro.active["A2"].value, "1")
        self.assertTrue(RegistroAuditoria.objects.filter(usuario=self.a, accion="Exportación Excel").exists())

    def test_vistas_ajenas(self):
        for nombre in ("detalle", "exportar_proceso_pdf"):
            self.assertEqual(self.client.get(reverse("procesos:" + nombre, args=[self.otro.pk])).status_code, 404)
        for nombre in ("dashboard", "calendario", "listado", "documentos", "agregar_evento", "crear"):
            resp = self.client.get(reverse("procesos:" + nombre))
            self.assertEqual(resp.status_code, 200)
            self.assertNotContains(resp, "PRIVADO")
            self.assertNotContains(resp, "RESERVAD")
            self.assertNotContains(resp, "Otra parte")
            if nombre == "dashboard":
                self.assertEqual(resp.context["total_procesos"], 1)
                self.assertEqual(resp.context["notificaciones_total"], 0)

    def test_alcance_api(self):
        for recurso in ("partes", "documentos", "acciones-futuras"):
            self.assertEqual(self.client.get(f"/api/{recurso}/").json()["count"], 0)
        for ruta in (f"procesos/{self.otro.pk}", f"documentos/{self.doc.pk}/download"):
            self.assertEqual(self.client.get(f"/api/{ruta}/").status_code, 404)
        self.assertEqual(self.client.get("/media/" + self.doc.archivo.name).status_code, 404)

    def test_filtros_api_no_revelan_procesos_ajenos(self):
        for recurso in ("documentos", "historial", "acciones-futuras"):
            resp = self.client.get(f"/api/{recurso}/", HTTP_ACCEPT="text/html")
            self.assertNotContains(resp, "PRIVADO")
            self.assertEqual(self.client.get(f"/api/{recurso}/", {"proceso": self.otro.pk}).status_code, 400)

    def test_lectura_administrativa(self):
        self.client.force_login(self.admin, backend="django.contrib.auth.backends.ModelBackend")
        self.assertEqual(self.client.get("/api/procesos/").json()["count"], 2)
        data = self.client.get("/api/documentos/").json()["results"][0]
        self.assertNotIn("ruta_archivo", data)
        self.assertNotIn("nombre_archivo_fisico", data)

    def test_creacion_y_traslado_de_tareas(self):
        url = "/api/acciones-futuras/"
        self.assertEqual(self.client.post(url, {"proceso": self.otro.pk, "descripcion": "x"}).status_code, 400)
        resp = self.client.post(url, {"proceso": self.propio.pk, "descripcion": "tarea"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(self.client.patch(url + str(resp.json()["id"]) + "/", {"proceso": self.otro.pk},
                                           content_type="application/json").status_code, 400)

    def test_operaciones_destructivas(self):
        url = f"/api/procesos/{self.propio.pk}/"
        self.assertEqual(self.client.delete(url).status_code, 405)
        self.assertEqual(self.client.patch(url, {"abogado_responsable_id": self.b.pk},
                                           content_type="application/json").status_code, 400)
        self.client.force_login(self.b, backend="django.contrib.auth.backends.ModelBackend")
        url = f"/api/documentos/{self.doc.pk}/"
        self.assertEqual(self.client.patch(url, {"estado": "eliminado"}, content_type="application/json").status_code, 405)
        self.assertEqual(self.client.delete(url).status_code, 405)

    def test_historial_por_edicion(self):
        url = f"/api/procesos/{self.propio.pk}/"
        resp = self.client.patch(url, {"estado_actual": self.final.pk}, content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(HistorialEstado.objects.get().estado_anterior, self.estado)

    def test_estado_y_transaccion(self):
        url = "/api/historial/"
        data = {"proceso": self.otro.pk, "estado_nuevo": self.final.pk}
        self.assertEqual(self.client.post(url, data).status_code, 400)
        data["proceso"] = self.propio.pk
        with patch.object(Proceso, "save", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.client.post(url, data)
        self.assertFalse(HistorialEstado.objects.exists())
        self.assertEqual(self.client.post(url, data).status_code, 201)
        self.assertEqual(HistorialEstado.objects.get().estado_anterior, self.estado)

    def test_correlativo_y_unicidad(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Proceso.objects.create(**self.base, nro_correlativo="1")
        data = {k: v.pk for k, v in self.base.items()}
        resp = self.client.post("/api/procesos/", data)
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.json()["nro_correlativo"], "5")

    def test_perfil_inactivo(self):
        self.a.perfil.activo = False
        self.a.perfil.save()
        for ruta in ("/api/procesos/", "/procesos/", "/procesos/exportar/excel/"):
            self.assertEqual(self.client.get(ruta).status_code, 403)

    def test_archivo_original_sobrevive_fallo(self):
        with patch.object(DocumentoProceso, "save", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            PDFService.retirar(self.doc, self.b, SimpleUploadedFile("nuevo.pdf", pdf_prueba("Nuevo")))
        self.doc.refresh_from_db()
        self.assertEqual(PDFService.obtener_ruta_segura(self.doc).read_bytes(), pdf_prueba("Original"))
        self.assertFalse(VersionDocumento.objects.exists())

    def test_lote_duplicado_revierte_expediente_y_archivo(self):
        from pathlib import Path
        from django.conf import settings
        media = Path(settings.MEDIA_ROOT)
        anteriores = set(media.rglob("*.pdf"))
        response = self.client.post(reverse("procesos:crear"), {
            "categoria": self.propio.categoria_id, "parte_activa": "Test A", "parte_pasiva": "Test B",
            "juzgado": "Juzgado", "estado_actual": self.estado.pk,
            "documentos": [SimpleUploadedFile("p.pdf", pdf_prueba("Igual")) for _ in range(2)],
        })
        self.assertContains(response, "No se registró el proceso")
        self.assertEqual(Proceso.objects.count(), 2)
        self.assertEqual(anteriores, set(media.rglob("*.pdf")))

    def test_retiro_conserva_version_privada(self):
        ruta = PDFService.obtener_ruta_segura(self.doc)
        PDFService.retirar(self.doc, self.b)
        self.assertTrue(ruta.is_file())
        self.assertEqual(VersionDocumento.objects.get().archivo, self.doc.archivo.name)
        self.assertFalse(DocumentoProceso.objects.filter(pk=self.doc.pk).exists())

    def test_pdf_incompleto(self):
        with self.assertRaises(PDFValidationError):
            PDFService.validar_archivo_pdf(SimpleUploadedFile("f.pdf", b"%PDF-1.4"))

    @override_settings(REQUIRE_ANTIVIRUS=True, CLAMAV_HOST="")
    def test_antivirus_obligatorio(self):
        with self.assertRaises(PDFValidationError):
            PDFService.validar_archivo_pdf(SimpleUploadedFile("f.pdf", pdf_prueba("Archivo")))

    def test_validadores(self):
        self.assertIn("password", UsuarioCreateForm({"password": "123"}).errors)
        self.assertIn("password", ResetearPasswordForm({"password": "123"}, user_instance=self.a).errors)

    @override_settings(AXES_ENABLED=True)
    def test_bloqueo_http(self):
        self.client.logout()
        for _ in range(5):
            self.client.post("/login/", {"username": "titular", "password": "incorrecta"})
        resp = self.client.post("/login/", {"username": "titular", "password": "Solo-pruebas-419"})
        self.assertIn(resp.status_code, [403, 429])
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(REQUIRE_ADMIN_OTP=True)
    def test_segundo_factor(self):
        self.client.force_login(self.admin, backend="django.contrib.auth.backends.ModelBackend")
        self.assertEqual(self.client.get("/api/procesos/").status_code, 403)
        self.assertRedirects(self.client.get("/admin/"), "/verificar/")
        dispositivo = TOTPDevice.objects.create(user=self.admin, name="Prueba")
        token = str(totp(dispositivo.bin_key)).zfill(6)
        self.assertEqual(self.client.post("/verificar/", {"token": token}).status_code, 302)
        self.assertEqual(self.client.get("/api/procesos/").status_code, 200)

    @override_settings(REQUIRE_ANTIVIRUS=True, CLAMAV_HOST="scanner.test")
    def test_respuestas_antivirus(self):
        with patch("procesos.services.pdf_service.socket.create_connection") as conectar:
            stream = conectar.return_value.__enter__.return_value.makefile.return_value.__enter__.return_value
            stream.read.side_effect = [b"stream: OK\0", b"stream: rejected\0"]
            PDFService.validar_archivo_pdf(SimpleUploadedFile("f.pdf", pdf_prueba("Aceptado")))
            with self.assertRaises(PDFValidationError):
                PDFService.validar_archivo_pdf(SimpleUploadedFile("f.pdf", pdf_prueba("Rechazado")))
            conectar.side_effect = TimeoutError
            with self.assertRaises(PDFValidationError):
                PDFService.validar_archivo_pdf(SimpleUploadedFile("f.pdf", pdf_prueba("Tiempo")))

    def test_anterior_titular_no_conserva_acceso(self):
        Proceso.objects.filter(pk=self.otro.pk).update(abogado_responsable=self.a)
        self.client.force_login(self.b, backend="django.contrib.auth.backends.ModelBackend")
        self.assertEqual(self.client.get(reverse("procesos:descargar_documento", args=[self.doc.pk])).status_code, 403)
        self.assertEqual(self.client.get(f"/api/documentos/{self.doc.pk}/download/").status_code, 404)

    def test_descargas_web_api_con_auditoria(self):
        self.client.force_login(self.b)
        contenido = PDFService.obtener_ruta_segura(self.doc).read_bytes()
        for url, accion in [
            (reverse("procesos:descargar_documento", args=[self.doc.pk]), "Descarga"),
            (f"/api/documentos/{self.doc.pk}/download/", "Descarga API"),
        ]:
            respuesta = self.client.get(url)
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta["X-Content-Type-Options"], "nosniff")
            self.assertIn("attachment", respuesta["Content-Disposition"])
            self.assertEqual(b"".join(respuesta.streaming_content), contenido)
            self.assertTrue(RegistroAuditoria.objects.filter(accion=accion, usuario=self.b).exists())

    def test_descargas_con_archivo_inaccesible(self):
        self.client.force_login(self.b)
        for error, codigo in [(FileNotFoundError, 404), (PermissionError, 400)]:
            with patch.object(PDFService, "obtener_ruta_segura", side_effect=error("ruta_interna")):
                web = self.client.get(reverse("procesos:descargar_documento", args=[self.doc.pk]))
                self.assertEqual(web.status_code, 302)
                api = self.client.get(f"/api/documentos/{self.doc.pk}/download/")
                self.assertNotContains(api, "ruta_interna", status_code=codigo)
        self.assertFalse(RegistroAuditoria.objects.filter(accion__startswith="Descarga").exists())

    def test_cierre_si_falla_auditoria(self):
        from procesos.descargas import descargar_pdf

        archivo = BytesIO(b"prueba")
        with patch("procesos.descargas.open", return_value=archivo), patch(
            "procesos.descargas.registrar", side_effect=RuntimeError
        ), self.assertRaises(RuntimeError):
            descargar_pdf(self.doc, "Descarga")
        self.assertTrue(archivo.closed)

    def test_lote_mixto_conserva_solo_validos(self):
        url = reverse("procesos:adjuntar_documento", args=[self.propio.pk])
        valido = pdf_prueba("Documento")
        archivos = [SimpleUploadedFile("a.pdf", valido), SimpleUploadedFile("b.pdf", b"texto"),
                    SimpleUploadedFile("c.pdf", valido)]
        self.assertEqual(self.client.post(url, {"documentos": archivos}).status_code, 302)
        self.assertEqual(self.propio.documentos.count(), 1)

    def test_lote_excesivo_no_guarda_archivos(self):
        url = reverse("procesos:adjuntar_documento", args=[self.propio.pk])
        archivos = [SimpleUploadedFile(f"{i}.pdf", pdf_prueba(str(i))) for i in range(6)]
        self.assertEqual(self.client.post(url, {"documentos": archivos}).status_code, 302)
        self.assertFalse(self.propio.documentos.exists())
