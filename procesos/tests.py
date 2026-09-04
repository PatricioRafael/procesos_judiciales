from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from catalogos.models import Categoria, EstadoProceso, Juzgado
from procesos.models import DocumentoProceso, HistorialEstado, Proceso
from usuarios.models import Perfil

CLAVE = "clave-de-prueba-123"


class ProcesoSmokeTest(TestCase):
    """Pruebas de humo: no cubren cada caso, pero detectan si el flujo básico
    de un expediente (crear, ver, cambiar de estado, exportar, permisos por
    rol) se rompe por un cambio futuro."""

    @classmethod
    def setUpTestData(cls):
        cls.categoria = Categoria.objects.create(nombre="Contencioso", orden=1)
        cls.juzgado = Juzgado.objects.create(nombre="Juzgado Primero Civil")
        cls.estado_inicial = EstadoProceso.objects.create(nombre="En trámite", orden=1)
        cls.estado_final = EstadoProceso.objects.create(nombre="Concluido", orden=2, es_final=True)

        cls.admin = User.objects.create_user("admin_juridico", password=CLAVE)
        cls.admin.perfil.rol = Perfil.Rol.ADMIN
        cls.admin.perfil.save()

        cls.abogado = User.objects.create_user("abogado_uno", password=CLAVE)
        cls.abogado.perfil.rol = Perfil.Rol.ABOGADO
        cls.abogado.perfil.save()

        cls.otro_abogado = User.objects.create_user("abogado_dos", password=CLAVE)
        cls.otro_abogado.perfil.rol = Perfil.Rol.ABOGADO
        cls.otro_abogado.perfil.save()

        cls.proceso = Proceso.objects.create(
            nro_correlativo="1",
            categoria=cls.categoria,
            juzgado=cls.juzgado,
            estado_actual=cls.estado_inicial,
            abogado_responsable=cls.abogado,
        )

    def test_dashboard_requiere_login(self):
        resp = self.client.get(reverse("procesos:dashboard"))
        self.assertEqual(resp.status_code, 302)

    def test_abogado_ve_el_listado(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        resp = self.client.get(reverse("procesos:listado"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.proceso.nro_correlativo)

    def test_abogado_no_puede_editar_proceso_ajeno(self):
        self.client.login(username="abogado_dos", password=CLAVE)
        resp = self.client.get(reverse("procesos:editar", args=[self.proceso.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_abogado_responsable_si_puede_editar(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        resp = self.client.get(reverse("procesos:editar", args=[self.proceso.pk]))
        self.assertEqual(resp.status_code, 200)

    def test_admin_juridico_crea_proceso(self):
        self.client.login(username="admin_juridico", password=CLAVE)
        resp = self.client.post(reverse("procesos:crear"), {
            "categoria": self.categoria.pk,
            "parte_activa": "Juan Perez",
            "parte_pasiva": "Maria Gomez",
            "juzgado": "Juzgado Segundo Civil",
            "estado_actual": self.estado_inicial.pk,
        })
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            Proceso.objects.filter(nro_correlativo="2", categoria=self.categoria).exists()
        )

    def test_cambiar_estado_actualiza_el_proceso_y_deja_historial(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        resp = self.client.post(
            reverse("procesos:agregar_historial", args=[self.proceso.pk]),
            {"estado_nuevo": self.estado_final.pk, "observacion": "Se resolvió el caso."},
        )
        self.assertEqual(resp.status_code, 302)
        self.proceso.refresh_from_db()
        self.assertEqual(self.proceso.estado_actual, self.estado_final)
        self.assertTrue(
            HistorialEstado.objects.filter(proceso=self.proceso, estado_nuevo=self.estado_final).exists()
        )

    def test_exportar_excel(self):
        self.client.login(username="admin_juridico", password=CLAVE)
        resp = self.client.get(reverse("procesos:exportar_excel"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def test_exportar_pdf_de_un_proceso(self):
        self.client.login(username="admin_juridico", password=CLAVE)
        resp = self.client.get(reverse("procesos:exportar_proceso_pdf", args=[self.proceso.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")

    def test_descargar_documento_anonimo_redirige_login(self):
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("prueba.pdf", b"%PDF-1.4\ntest"),
            descripcion="prueba.pdf",
        )
        resp = self.client.get(reverse("procesos:descargar_documento", args=[doc.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp.url)

    def test_descargar_documento_autenticado(self):
        self.proceso.nurej = "7012345"
        self.proceso.save()
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("test_doc.pdf", b"%PDF-1.4\ncontenido de prueba"),
            descripcion="test_doc.pdf",
        )
        self.client.login(username="abogado_uno", password=CLAVE)

        from django.utils import timezone
        fecha_actual = timezone.now().strftime("%Y-%m-%d")

        # Debe forzar descarga (attachment) con el NUREJ y la fecha actual en el nombre
        resp = self.client.get(reverse("procesos:descargar_documento", args=[doc.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertIn("attachment", resp["Content-Disposition"])
        self.assertIn(f"7012345_{fecha_actual}.pdf", resp["Content-Disposition"])

    def test_adjuntar_documento_proceso_valido(self):
        self.proceso.nurej = "888999"
        self.proceso.save()
        self.client.login(username="abogado_uno", password=CLAVE)
        archivo = SimpleUploadedFile("nuevo.pdf", b"%PDF-1.4\nvalido", content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo]},
        )
        self.assertEqual(resp.status_code, 302)

        from django.utils import timezone
        fecha_actual = timezone.now().strftime("%Y-%m-%d")
        esperado = f"888999_{fecha_actual}.pdf"

        self.assertTrue(
            DocumentoProceso.objects.filter(proceso=self.proceso, descripcion=esperado).exists()
        )

    def test_adjuntar_documento_proceso_invalido_rechazado(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        archivo_falso = SimpleUploadedFile("falso.pdf", b"NO_ES_PDF", content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo_falso]},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(
            DocumentoProceso.objects.filter(proceso=self.proceso, descripcion="falso.pdf").exists()
        )

    def test_adjuntar_documento_abogado_ajeno_denegado(self):
        self.client.login(username="abogado_dos", password=CLAVE)
        archivo = SimpleUploadedFile("ajeno.pdf", b"%PDF-1.4\nvalido", content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo]},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(
            DocumentoProceso.objects.filter(proceso=self.proceso, descripcion="ajeno.pdf").exists()
        )

    def test_adjuntar_mas_de_5_documentos_totales_rechazado(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        # Crear 4 documentos previos
        for i in range(4):
            DocumentoProceso.objects.create(
                proceso=self.proceso,
                archivo=SimpleUploadedFile(f"doc_{i}.pdf", b"%PDF-1.4\nvalido"),
                descripcion=f"doc_{i}.pdf",
            )
        self.assertEqual(self.proceso.documentos.count(), 4)

        # Intentar subir 2 más (4 + 2 = 6 > 5)
        archivos = [
            SimpleUploadedFile("extra_1.pdf", b"%PDF-1.4\nvalido", content_type="application/pdf"),
            SimpleUploadedFile("extra_2.pdf", b"%PDF-1.4\nvalido", content_type="application/pdf"),
        ]
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": archivos},
        )
        self.assertEqual(resp.status_code, 302)
        # El conteo debe seguir siendo 4, no debe haberse creado ninguno de los dos
        self.assertEqual(self.proceso.documentos.count(), 4)

    def test_crear_proceso_con_mas_de_5_archivos_rechazado(self):
        self.client.login(username="admin_juridico", password=CLAVE)
        archivos = [
            SimpleUploadedFile(f"arch_{i}.pdf", b"%PDF-1.4\nvalido", content_type="application/pdf")
            for i in range(6)
        ]
        resp = self.client.post(reverse("procesos:crear"), {
            "categoria": self.categoria.pk,
            "parte_activa": "Parte Uno",
            "parte_pasiva": "Parte Dos",
            "juzgado": "Juzgado Primero Civil",
            "estado_actual": self.estado_inicial.pk,
            "documentos": archivos,
        })
        # Debe re-renderizar con error, no redirigir (código 200)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Proceso.objects.filter(partes__parte__nombre="Parte Uno").exists())

    def test_reemplazar_documento_valido(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        self.proceso.nurej = "777666"
        self.proceso.save()
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("viejo.pdf", b"%PDF-1.4\nviejo"),
            descripcion="viejo.pdf",
        )
        nuevo_archivo = SimpleUploadedFile("nuevo_reemplazo.pdf", b"%PDF-1.4\nnuevo", content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:reemplazar_documento", args=[doc.pk]),
            {"nuevo_documento": nuevo_archivo},
        )
        self.assertEqual(resp.status_code, 302)
        doc.refresh_from_db()
        from django.utils import timezone
        fecha_actual = timezone.now().strftime("%Y-%m-%d")
        self.assertIn("777666", doc.descripcion)
        self.assertIn(fecha_actual, doc.descripcion)

    def test_reemplazar_documento_invalido_rechazado(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("original.pdf", b"%PDF-1.4\noriginal"),
            descripcion="original.pdf",
        )
        archivo_invalido = SimpleUploadedFile("fake.pdf", b"NO_VALIDO", content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:reemplazar_documento", args=[doc.pk]),
            {"nuevo_documento": archivo_invalido},
        )
        self.assertEqual(resp.status_code, 302)
        doc.refresh_from_db()
        self.assertEqual(doc.descripcion, "original.pdf")

    def test_reemplazar_documento_abogado_ajeno_denegado(self):
        self.client.login(username="abogado_dos", password=CLAVE)
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("original.pdf", b"%PDF-1.4\noriginal"),
            descripcion="original.pdf",
        )
        nuevo = SimpleUploadedFile("intento.pdf", b"%PDF-1.4\nvalido", content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:reemplazar_documento", args=[doc.pk]),
            {"nuevo_documento": nuevo},
        )
        self.assertEqual(resp.status_code, 302)
        doc.refresh_from_db()
        self.assertEqual(doc.descripcion, "original.pdf")

    def test_eliminar_documento_exitoso(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("a_eliminar.pdf", b"%PDF-1.4\ncontenido"),
            descripcion="a_eliminar.pdf",
        )
        resp = self.client.post(reverse("procesos:eliminar_documento", args=[doc.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(DocumentoProceso.objects.filter(pk=doc.pk).exists())

    def test_eliminar_documento_abogado_ajeno_denegado(self):
        self.client.login(username="abogado_dos", password=CLAVE)
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("protegido.pdf", b"%PDF-1.4\ncontenido"),
            descripcion="protegido.pdf",
        )
        resp = self.client.post(reverse("procesos:eliminar_documento", args=[doc.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(DocumentoProceso.objects.filter(pk=doc.pk).exists())



