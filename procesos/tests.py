from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from catalogos.models import Categoria, EstadoProceso, Juzgado
from procesos.models import DocumentoProceso, HistorialEstado, Proceso
from usuarios.models import Perfil

def pdf_prueba(texto):
    from io import BytesIO
    from reportlab.pdfgen.canvas import Canvas

    buffer = BytesIO()
    pdf = Canvas(buffer, invariant=True)
    pdf.drawString(20, 100, texto)
    pdf.save()
    return buffer.getvalue()


CLAVE = "clave-de-prueba-123"


class ProcesoSmokeTest(TestCase):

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

    def test_membrete_en_ambas_orientaciones_y_paginas(self):
        from io import BytesIO
        from pypdf import PdfReader

        self.client.force_login(self.admin)
        HistorialEstado.objects.bulk_create([
            HistorialEstado(proceso=self.proceso, estado_nuevo=self.estado_inicial,
                            observacion="Texto <b>literal</b> & revisión")
            for _ in range(35)
        ])
        for nombre, args, dimensiones, encabezado in [
            ("exportar_pdf", [], (792, 612), "NUREJ"),
            ("exportar_proceso_pdf", [self.proceso.pk], (612, 792), "Observación"),
        ]:
            with self.subTest(nombre=nombre):
                respuesta = self.client.get(reverse("procesos:" + nombre, args=args))
                self.assertEqual(respuesta.status_code, 200)
                paginas = PdfReader(BytesIO(respuesta.content)).pages
                if args:
                    self.assertGreater(len(paginas), 1)
                    self.assertIn("<b>literal</b>", paginas[0].extract_text())
                for pagina in paginas:
                    self.assertEqual((pagina.mediabox.width, pagina.mediabox.height), dimensiones)
                    self.assertIn(encabezado, pagina.extract_text())
                    self.assertIn(b" Do", pagina.get_contents().get_data())
                    self.assertEqual(len(pagina.images), 1)

    def test_descargar_documento_anonimo_redirige_login(self):
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("prueba.pdf", pdf_prueba("test")),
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
            archivo=SimpleUploadedFile("test_doc.pdf", pdf_prueba("contenido de prueba")),
            descripcion="7012345_2026-09-04_12-00-00.pdf",
        )
        self.client.login(username="abogado_uno", password=CLAVE)

        resp = self.client.get(reverse("procesos:descargar_documento", args=[doc.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(b"".join(resp.streaming_content).startswith(b"%PDF-"))
        self.assertIn("attachment", resp["Content-Disposition"])
        self.assertIn("7012345_2026-09-04_12-00-00.pdf", resp["Content-Disposition"])

    def test_adjuntar_documento_proceso_valido(self):
        self.proceso.nurej = "888999"
        self.proceso.save()
        self.client.login(username="abogado_uno", password=CLAVE)
        archivo = SimpleUploadedFile("nuevo.pdf", pdf_prueba("valido"), content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo]},
        )
        self.assertEqual(resp.status_code, 302)

        doc = DocumentoProceso.objects.filter(proceso=self.proceso).first()
        self.assertIsNotNone(doc)
        self.assertEqual(doc.nombre_original, "nuevo.pdf")
        self.assertTrue(doc.nombre_archivo_fisico.endswith(".pdf"))
        self.assertIsNotNone(doc.uuid)
        self.assertIsNotNone(doc.hash_sha256)

    def test_adjuntar_documento_proceso_invalido_rechazado(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        archivo_falso = SimpleUploadedFile("falso.pdf", b"NO_ES_PDF", content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo_falso]},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(
            DocumentoProceso.objects.filter(proceso=self.proceso, nombre_original="falso.pdf").exists()
        )

    def test_adjuntar_documento_abogado_ajeno_denegado(self):
        self.client.login(username="abogado_dos", password=CLAVE)
        archivo = SimpleUploadedFile("ajeno.pdf", pdf_prueba("valido"), content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo]},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(
            DocumentoProceso.objects.filter(proceso=self.proceso, nombre_original="ajeno.pdf").exists()
        )

    def test_adjuntar_mas_de_5_documentos_totales_rechazado(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        for i in range(4):
            DocumentoProceso.objects.create(
                proceso=self.proceso,
                archivo=SimpleUploadedFile(f"doc_{i}.pdf", pdf_prueba("valido")),
                descripcion=f"doc_{i}.pdf",
                nombre_original=f"doc_{i}.pdf",
                nombre_documento=f"doc_{i}",
                hash_sha256=f"hash_previo_{i}",
            )
        self.assertEqual(self.proceso.documentos.count(), 4)

        archivos = [
            SimpleUploadedFile("extra_1.pdf", pdf_prueba("extra1"), content_type="application/pdf"),
            SimpleUploadedFile("extra_2.pdf", pdf_prueba("extra2"), content_type="application/pdf"),
        ]
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": archivos},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.proceso.documentos.count(), 4)

    def test_crear_proceso_con_mas_de_5_archivos_rechazado(self):
        self.client.login(username="admin_juridico", password=CLAVE)
        archivos = [
            SimpleUploadedFile(f"arch_{i}.pdf", pdf_prueba(f"valido_{i}"), content_type="application/pdf")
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
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Proceso.objects.filter(partes__parte__nombre="Parte Uno").exists())

    def test_reemplazar_documento_valido(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        self.proceso.nurej = "777666"
        self.proceso.save()
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("viejo.pdf", pdf_prueba("viejo")),
            descripcion="viejo.pdf",
            nombre_original="viejo.pdf",
            nombre_documento="viejo",
            hash_sha256="hash_antiguo_reemplazo",
        )
        nuevo_archivo = SimpleUploadedFile("nuevo_reemplazo.pdf", pdf_prueba("nuevo"), content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:reemplazar_documento", args=[doc.pk]),
            {"nuevo_documento": nuevo_archivo},
        )
        self.assertEqual(resp.status_code, 302)
        doc.refresh_from_db()
        self.assertEqual(doc.nombre_original, "nuevo_reemplazo.pdf")
        self.assertTrue(doc.nombre_archivo_fisico.endswith(".pdf"))
        self.assertIsNotNone(doc.hash_sha256)

    def test_reemplazar_documento_invalido_rechazado(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("original.pdf", pdf_prueba("original")),
            descripcion="original.pdf",
            nombre_original="original.pdf",
            hash_sha256="hash_orig_invalido",
        )
        archivo_invalido = SimpleUploadedFile("fake.pdf", b"NO_VALIDO", content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:reemplazar_documento", args=[doc.pk]),
            {"nuevo_documento": archivo_invalido},
        )
        self.assertEqual(resp.status_code, 302)
        doc.refresh_from_db()
        self.assertEqual(doc.nombre_original, "original.pdf")

    def test_reemplazar_documento_abogado_ajeno_denegado(self):
        self.client.login(username="abogado_dos", password=CLAVE)
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("original.pdf", pdf_prueba("original")),
            descripcion="original.pdf",
            nombre_original="original.pdf",
            hash_sha256="hash_orig_ajeno",
        )
        nuevo = SimpleUploadedFile("intento.pdf", pdf_prueba("valido"), content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:reemplazar_documento", args=[doc.pk]),
            {"nuevo_documento": nuevo},
        )
        self.assertEqual(resp.status_code, 302)
        doc.refresh_from_db()
        self.assertEqual(doc.nombre_original, "original.pdf")

    def test_eliminar_documento_exitoso(self):
        self.client.login(username="abogado_uno", password=CLAVE)
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("a_eliminar.pdf", pdf_prueba("contenido")),
            descripcion="a_eliminar.pdf",
            hash_sha256="hash_a_eliminar",
        )
        resp = self.client.post(reverse("procesos:eliminar_documento", args=[doc.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(DocumentoProceso.objects.filter(pk=doc.pk).exists())

    def test_eliminar_documento_abogado_ajeno_denegado(self):
        self.client.login(username="abogado_dos", password=CLAVE)
        doc = DocumentoProceso.objects.create(
            proceso=self.proceso,
            archivo=SimpleUploadedFile("protegido.pdf", pdf_prueba("contenido")),
            descripcion="protegido.pdf",
            hash_sha256="hash_protegido",
        )
        resp = self.client.post(reverse("procesos:eliminar_documento", args=[doc.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(DocumentoProceso.objects.filter(pk=doc.pk).exists())

    def test_adjuntar_multiples_archivos_nombres_unicos(self):
        self.proceso.nurej = "555444"
        self.proceso.save()
        self.client.login(username="abogado_uno", password=CLAVE)
        arch1 = SimpleUploadedFile("f1.pdf", pdf_prueba("f1_contenido_distinto_1"), content_type="application/pdf")
        arch2 = SimpleUploadedFile("f2.pdf", pdf_prueba("f2_contenido_distinto_2"), content_type="application/pdf")
        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [arch1, arch2]},
        )
        self.assertEqual(resp.status_code, 302)
        docs = list(DocumentoProceso.objects.filter(proceso=self.proceso))
        self.assertEqual(len(docs), 2)
        uuids = [str(d.uuid) for d in docs]
        archivos_fisicos = [d.nombre_archivo_fisico for d in docs]
        self.assertEqual(len(uuids), len(set(uuids)))
        self.assertEqual(len(archivos_fisicos), len(set(archivos_fisicos)))

    def test_borrar_y_subir_no_repite_nombres(self):
        self.proceso.nurej = "111222"
        self.proceso.save()
        self.client.login(username="abogado_uno", password=CLAVE)
        arch1 = SimpleUploadedFile("doc1.pdf", pdf_prueba("d1_contenido_uno"), content_type="application/pdf")
        self.client.post(reverse("procesos:adjuntar_documento", args=[self.proceso.pk]), {"documentos": [arch1]})
        
        doc1 = DocumentoProceso.objects.get(proceso=self.proceso)

        self.client.post(reverse("procesos:eliminar_documento", args=[doc1.pk]))
        self.assertFalse(DocumentoProceso.objects.filter(pk=doc1.pk).exists())

        arch2 = SimpleUploadedFile("doc2.pdf", pdf_prueba("d2_contenido_dos"), content_type="application/pdf")
        self.client.post(reverse("procesos:adjuntar_documento", args=[self.proceso.pk]), {"documentos": [arch2]})

        doc2 = DocumentoProceso.objects.get(proceso=self.proceso)
        self.assertNotEqual(str(doc1.uuid), str(doc2.uuid))
        self.assertNotEqual(doc1.nombre_archivo_fisico, doc2.nombre_archivo_fisico)


class PDFSubsystemDetailedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.categoria = Categoria.objects.create(nombre="Penal", orden=1)
        cls.juzgado = Juzgado.objects.create(nombre="Juzgado Penal 1")
        cls.estado = EstadoProceso.objects.create(nombre="En trámite", orden=1)

        cls.admin = User.objects.create_user("admin_test", password=CLAVE)
        cls.admin.perfil.rol = Perfil.Rol.ADMIN
        cls.admin.perfil.save()

        cls.abogado = User.objects.create_user("abogado_dueno", password=CLAVE)
        cls.abogado.perfil.rol = Perfil.Rol.ABOGADO
        cls.abogado.perfil.save()

        cls.abogado_ajeno = User.objects.create_user("abogado_ajeno", password=CLAVE)
        cls.abogado_ajeno.perfil.rol = Perfil.Rol.ABOGADO
        cls.abogado_ajeno.perfil.save()

        cls.proceso = Proceso.objects.create(
            nro_correlativo="100",
            categoria=cls.categoria,
            juzgado=cls.juzgado,
            estado_actual=cls.estado,
            abogado_responsable=cls.abogado,
        )

    def test_1_subir_pdf_valido_uuid_y_sha256(self):
        self.client.login(username="abogado_dueno", password=CLAVE)
        contenido = pdf_prueba("Contenido de prueba institucional unico 1")
        archivo = SimpleUploadedFile("demanda_inicial.pdf", contenido, content_type="application/pdf")

        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo], "nombre_documento": "Demanda Inicial"},
        )
        self.assertEqual(resp.status_code, 302)

        doc = DocumentoProceso.objects.filter(proceso=self.proceso).first()
        self.assertIsNotNone(doc)
        self.assertEqual(doc.nombre_documento, "Demanda Inicial")
        self.assertEqual(doc.nombre_original, "demanda_inicial.pdf")
        self.assertEqual(doc.extension, "pdf")
        self.assertEqual(doc.mime_type, "application/pdf")
        self.assertTrue(doc.nombre_archivo_fisico.endswith(".pdf"))
        self.assertEqual(f"{doc.uuid}.pdf", doc.nombre_archivo_fisico)
        self.assertIsNotNone(doc.hash_sha256)
        self.assertEqual(len(doc.hash_sha256), 64)
        self.assertEqual(doc.estado, "activo")

    def test_2_subir_archivo_no_pdf_rechazado(self):
        self.client.login(username="abogado_dueno", password=CLAVE)
        contenido_falso = b"Esto es un texto normal fingiendo ser PDF"
        archivo_falso = SimpleUploadedFile("trampa.pdf", contenido_falso, content_type="application/pdf")

        resp = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo_falso]},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(DocumentoProceso.objects.filter(proceso=self.proceso, nombre_original="trampa.pdf").exists())

    def test_3_subir_pdf_supera_tamanio_maximo_rechazado(self):
        from procesos.services.pdf_service import PDFService, PDFValidationError
        from django.core.files.uploadedfile import InMemoryUploadedFile
        import io

        stream = io.BytesIO(b"%PDF-1.4\n" + b"0" * 100)
        archivo_grande = InMemoryUploadedFile(
            file=stream,
            field_name="archivo",
            name="pesado.pdf",
            content_type="application/pdf",
            size=11 * 1024 * 1024,
            charset=None,
        )

        with self.assertRaises(PDFValidationError) as ctx:
            PDFService.validar_archivo_pdf(archivo_grande)
        self.assertIn("10 MB", str(ctx.exception))

    def test_4_deteccion_duplicados_mismo_hash_rechazado(self):
        self.client.login(username="abogado_dueno", password=CLAVE)
        contenido = pdf_prueba("Documento identico para test de hash")
        arch1 = SimpleUploadedFile("original.pdf", contenido, content_type="application/pdf")
        
        resp1 = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [arch1]},
        )
        self.assertEqual(resp1.status_code, 302)
        self.assertEqual(DocumentoProceso.objects.filter(proceso=self.proceso).count(), 1)

        arch2 = SimpleUploadedFile("copia_con_otro_nombre.pdf", contenido, content_type="application/pdf")
        resp2 = self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [arch2]},
        )
        self.assertEqual(resp2.status_code, 302)
        self.assertEqual(DocumentoProceso.objects.filter(proceso=self.proceso).count(), 1)

    def test_5_permitir_mismo_nombre_contenido_distinto(self):
        self.client.login(username="abogado_dueno", password=CLAVE)
        arch1 = SimpleUploadedFile("informe.pdf", pdf_prueba("Version 1"), content_type="application/pdf")
        self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [arch1]},
        )

        arch2 = SimpleUploadedFile("informe.pdf", pdf_prueba("Version 2 con datos nuevos"), content_type="application/pdf")
        self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [arch2]},
        )

        docs = DocumentoProceso.objects.filter(proceso=self.proceso, nombre_original="informe.pdf")
        self.assertEqual(docs.count(), 2)
        self.assertNotEqual(docs[0].hash_sha256, docs[1].hash_sha256)
        self.assertNotEqual(docs[0].nombre_archivo_fisico, docs[1].nombre_archivo_fisico)

    def test_6_renombrar_documento_solo_bd_no_fisico(self):
        self.client.login(username="abogado_dueno", password=CLAVE)
        archivo = SimpleUploadedFile("memorial.pdf", pdf_prueba("Memorial de contestacion"), content_type="application/pdf")
        self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo]},
        )
        doc = DocumentoProceso.objects.get(proceso=self.proceso)
        ruta_fisica_antes = doc.archivo.name
        nombre_fisico_antes = doc.nombre_archivo_fisico

        resp = self.client.post(
            reverse("procesos:renombrar_documento", args=[doc.pk]),
            {"nombre_documento": "Memorial Contestación Final"},
        )
        self.assertEqual(resp.status_code, 302)

        doc.refresh_from_db()
        self.assertEqual(doc.nombre_documento, "Memorial Contestación Final")
        self.assertEqual(doc.archivo.name, ruta_fisica_antes)
        self.assertEqual(doc.nombre_archivo_fisico, nombre_fisico_antes)

    def test_7_descargar_archivo_coincide_nombre_descriptivo(self):
        self.client.login(username="abogado_dueno", password=CLAVE)
        archivo = SimpleUploadedFile("prueba.pdf", pdf_prueba("Descarga test"), content_type="application/pdf")
        self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo], "nombre_documento": "Sentencia Definitiva"},
        )
        doc = DocumentoProceso.objects.get(proceso=self.proceso)

        resp = self.client.get(reverse("procesos:descargar_documento", args=[doc.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(b"".join(resp.streaming_content).startswith(b"%PDF-"))
        self.assertIn('attachment; filename="Sentencia Definitiva.pdf"', resp["Content-Disposition"])
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")

    def test_8_descargar_documento_sin_permisos_o_inactivo(self):
        archivo = SimpleUploadedFile("privado.pdf", pdf_prueba("Privado"), content_type="application/pdf")
        self.client.login(username="abogado_dueno", password=CLAVE)
        self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo]},
        )
        doc = DocumentoProceso.objects.get(proceso=self.proceso)

        self.client.login(username="abogado_ajeno", password=CLAVE)
        resp_ajeno = self.client.get(reverse("procesos:descargar_documento", args=[doc.pk]))
        self.assertEqual(resp_ajeno.status_code, 403)

        self.client.login(username="abogado_dueno", password=CLAVE)
        doc.estado = "inactivo"
        doc.save()
        resp_inactivo = self.client.get(reverse("procesos:descargar_documento", args=[doc.pk]))
        self.assertEqual(resp_inactivo.status_code, 404)

    def test_9_api_endpoints_download_y_renombrar(self):
        self.client.login(username="abogado_dueno", password=CLAVE)
        archivo = SimpleUploadedFile("api_doc.pdf", pdf_prueba("API test"), content_type="application/pdf")
        self.client.post(
            reverse("procesos:adjuntar_documento", args=[self.proceso.pk]),
            {"documentos": [archivo], "nombre_documento": "Documento Inicial API"},
        )
        doc = DocumentoProceso.objects.get(proceso=self.proceso)

        url_download = f"/api/documentos/{doc.pk}/download/"
        resp_api_download = self.client.get(url_download)
        self.assertTrue(b"".join(resp_api_download.streaming_content).startswith(b"%PDF-"))
        self.assertEqual(resp_api_download.status_code, 200)
        self.assertIn('attachment; filename="Documento Inicial API.pdf"', resp_api_download["Content-Disposition"])

        url_rename = f"/api/documentos/{doc.pk}/renombrar/"
        resp_api_rename = self.client.post(url_rename, {"nombre_documento": "Nombre Renovado API"}, content_type="application/json")
        self.assertEqual(resp_api_rename.status_code, 200)
        data = resp_api_rename.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["documento"]["nombre_documento"], "Nombre Renovado API")

        doc.refresh_from_db()
        self.assertEqual(doc.nombre_documento, "Nombre Renovado API")





