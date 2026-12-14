import os
import socket
import struct
import logging
from django.db import transaction
from django.forms.models import model_to_dict
from django.core.serializers.json import DjangoJSONEncoder
import json
from pypdf import PdfReader
from procesos.acceso import procesos_visibles
from procesos.models import VersionDocumento
from usuarios.auditoria import registrar
import re
import uuid
import hashlib
from pathlib import Path
from django.conf import settings
from django.utils import timezone
from django.core.files.storage import default_storage

logger = logging.getLogger(__name__)


def analizar_antivirus(archivo):
    """Clamd INSTREAM en la red privada. Fallo cerrado si el servicio no responde."""
    if not settings.CLAMAV_HOST:
        if settings.REQUIRE_ANTIVIRUS:
            raise PDFValidationError("El antivirus no está configurado.", "av_unavailable")
        return
    try:
        with socket.create_connection((settings.CLAMAV_HOST, 3310), timeout=15) as sock:
            sock.sendall(b"zINSTREAM\0")
            archivo.seek(0)
            while bloque := archivo.read(65536):
                sock.sendall(struct.pack("!I", len(bloque)) + bloque)
            sock.sendall(struct.pack("!I", 0))
            with sock.makefile("rb") as stream:
                respuesta = stream.read(256).rstrip(b"\0")
            if respuesta != b"stream: OK":
                raise PDFValidationError("Archivo rechazado por el antivirus.", "av_rejected")
    except OSError as exc:
        raise PDFValidationError("Antivirus no disponible.", "av_unavailable") from exc
    finally:
        archivo.seek(0)


MAX_PDF_SIZE_MB = 10
MAX_PDF_SIZE_BYTES = MAX_PDF_SIZE_MB * 1024 * 1024


class PDFValidationError(Exception):
    def __init__(self, message, code="pdf_invalid"):
        super().__init__(message)
        self.message = message
        self.code = code


class PDFDuplicateError(Exception):
    def __init__(self, message, existing_doc=None):
        super().__init__(message)
        self.message = message
        self.existing_doc = existing_doc


class PDFService:
    @staticmethod
    def sanitizar_nombre(nombre: str) -> str:
        if not nombre:
            return "documento"
        nombre = os.path.basename(str(nombre).strip().replace("\\", "/"))
        nombre = "".join(c for c in nombre if c.isprintable())
        nombre = re.sub(r'[^\w\s\.\-\(\)áéíóúÁÉÍÓÚñÑüÜ]', '_', nombre)
        nombre = re.sub(r'\.{2,}', '.', nombre)
        nombre = re.sub(r'\s+', ' ', nombre).strip()
        nombre = nombre.lstrip('.')
        if not nombre:
            nombre = "documento"
        return nombre[:200]

    @staticmethod
    def validar_archivo_pdf(archivo, max_size_bytes=MAX_PDF_SIZE_BYTES) -> None:
        if not archivo:
            raise PDFValidationError("No se proporcionó ningún archivo.", code="archivo_faltante")

        nombre = getattr(archivo, "name", "")
        if not nombre.lower().endswith(".pdf"):
            raise PDFValidationError(
                f"El archivo '{nombre}' no tiene extensión .pdf. Solo se aceptan archivos PDF.",
                code="extension_invalida"
            )

        size = getattr(archivo, "size", 0)
        if size <= 0:
            raise PDFValidationError("El archivo está vacío.", code="archivo_vacio")

        if size > max_size_bytes:
            max_mb = max_size_bytes / (1024 * 1024)
            actual_mb = size / (1024 * 1024)
            raise PDFValidationError(
                f"El archivo supera el tamaño máximo permitido de {max_mb:.0f} MB (pesa {actual_mb:.1f} MB).",
                code="tamano_excedido"
            )

        pos_original = archivo.tell() if hasattr(archivo, "tell") else 0
        cabecera = archivo.read(5)
        if hasattr(archivo, "seek"):
            archivo.seek(pos_original)

        if cabecera != b"%PDF-":
            raise PDFValidationError(
                "El contenido del archivo no corresponde a un documento PDF válido (cabecera corrupta o inválida).",
                code="contenido_invalido"
            )

        analizar_antivirus(archivo)
        PDFService._validar_estructura(archivo, pos_original)

    @staticmethod
    def _validar_estructura(archivo, pos_original):
        try:
            archivo.seek(0)
            pdf = PdfReader(archivo, strict=True)
            if pdf.is_encrypted or not len(pdf.pages):
                raise ValueError("PDF cifrado o vacío")
            for pagina in pdf.pages:
                if pagina.get("/Type") != "/Page":
                    raise ValueError("Página inválida")
        except Exception as exc:
            raise PDFValidationError("PDF ilegible, cifrado o incompleto.", "pdf_structure") from exc
        finally:
            archivo.seek(pos_original)

    @staticmethod
    def calcular_hash_sha256(archivo) -> str:
        sha256 = hashlib.sha256()
        pos_original = archivo.tell() if hasattr(archivo, "tell") else 0
        if hasattr(archivo, "seek"):
            archivo.seek(0)

        if hasattr(archivo, "chunks"):
            for chunk in archivo.chunks(chunk_size=65536):
                sha256.update(chunk)
        else:
            while True:
                chunk = archivo.read(65536)
                if not chunk:
                    break
                sha256.update(chunk)

        if hasattr(archivo, "seek"):
            archivo.seek(pos_original)

        return sha256.hexdigest()

    @classmethod
    @transaction.atomic
    def procesar_y_guardar_pdf(cls, archivo, proceso, usuario, nombre_descriptivo=None, permitir_duplicado=False):
        from procesos.models import DocumentoProceso

        cls.validar_archivo_pdf(archivo)
        proceso = procesos_visibles(usuario).select_for_update().get(pk=proceso.pk)
        if proceso.documentos.filter(estado="activo").count() >= 5:
            raise PDFValidationError("Se alcanzó el límite de cinco documentos.", "limit")
        hash_sha256 = cls.calcular_hash_sha256(archivo)

        doc_existente = DocumentoProceso.objects.filter(
            proceso=proceso,
            hash_sha256=hash_sha256,
            estado="activo"
        ).first()

        if doc_existente and not permitir_duplicado:
            fecha_str = doc_existente.fecha_subida.strftime("%d/%m/%Y %H:%M") if doc_existente.fecha_subida else ""
            raise PDFDuplicateError(
                f"Ya existe un documento con idéntico contenido en este proceso: '{doc_existente.nombre_documento}' "
                f"(subido el {fecha_str}).",
                existing_doc=doc_existente
            )

        doc_uuid = uuid.uuid4()
        nombre_fisico = f"{doc_uuid}.pdf"
        ahora = timezone.localtime(timezone.now()) if getattr(settings, "USE_TZ", False) else timezone.now()
        ruta_relativa = f"pdf/{ahora.strftime('%Y/%m/%d')}/{nombre_fisico}"

        nombre_original_limpio = cls.sanitizar_nombre(archivo.name)
        if not nombre_descriptivo or not str(nombre_descriptivo).strip():
            nombre_base = os.path.splitext(nombre_original_limpio)[0]
            nombre_descriptivo = nombre_base or f"Documento {doc_uuid}"
        else:
            nombre_descriptivo = cls.sanitizar_nombre(nombre_descriptivo)

        pos_original = archivo.tell() if hasattr(archivo, "tell") else 0
        if hasattr(archivo, "seek"):
            archivo.seek(0)

        nombre_guardado = default_storage.save(ruta_relativa, archivo)

        if hasattr(archivo, "seek"):
            archivo.seek(pos_original)

        try:
            doc = DocumentoProceso.objects.create(
                proceso=proceso,
                uuid=doc_uuid,
                nombre_documento=nombre_descriptivo,
                nombre_original=nombre_original_limpio,
                nombre_archivo_fisico=nombre_fisico,
                ruta_archivo=nombre_guardado,
                archivo=nombre_guardado,
                extension="pdf",
                mime_type="application/pdf",
                tamanio=archivo.size,
                hash_sha256=hash_sha256,
                subido_por=usuario,
                estado="activo",
                descripcion=f"{nombre_descriptivo}.pdf" if not nombre_descriptivo.lower().endswith(".pdf") else nombre_descriptivo
            )
        except Exception:
            cls.limpiar_fallido(nombre_guardado)
            raise
        return doc

    @staticmethod
    def limpiar_fallido(nombre):
        try:
            default_storage.delete(nombre)
        except OSError:
            logger.exception("Revisar fichero pendiente de conciliación")

    @staticmethod
    def _archivar(doc, usuario, motivo):
        meta = model_to_dict(doc, exclude=["archivo"])
        meta.update(uuid=str(doc.uuid), fecha_subida=doc.fecha_subida,
                    fecha_actualizacion=doc.fecha_actualizacion)
        VersionDocumento.objects.create(
            proceso=doc.proceso, documento_id=doc.pk, archivo=doc.archivo.name,
            usuario=usuario, motivo=motivo,
            metadatos=json.loads(json.dumps(meta, cls=DjangoJSONEncoder)),
        )

    @classmethod
    def retirar(cls, doc, usuario, nuevo=None):
        from procesos.models import DocumentoProceso

        if nuevo is not None:
            cls.validar_archivo_pdf(nuevo)
            digest = cls.calcular_hash_sha256(nuevo)
        with transaction.atomic():
            proceso = procesos_visibles(usuario).select_for_update().get(pk=doc.proceso_id)
            actual = DocumentoProceso.objects.select_for_update().get(
                pk=doc.pk, proceso=proceso, estado="activo", uuid=doc.uuid
            )
            cls._archivar(actual, usuario, "reemplazo" if nuevo is not None else "retiro")
            if nuevo is None:
                actual.delete()
                return
            identificador = uuid.uuid4()
            ruta = f"pdf/{timezone.now():%Y/%m/%d}/{identificador}.pdf"
            nuevo.seek(0)
            nombre = default_storage.save(ruta, nuevo)
            try:
                actual.uuid = identificador
                actual.nombre_original = cls.sanitizar_nombre(nuevo.name)
                actual.nombre_archivo_fisico = Path(nombre).name
                actual.ruta_archivo = actual.archivo = nombre
                actual.tamanio = nuevo.size
                actual.hash_sha256 = digest
                actual.subido_por = usuario
                actual.save()
                registrar("Documento actualizado", "Gestión Documental", {"documento": actual.pk})
            except Exception:
                cls.limpiar_fallido(nombre)
                raise

    @classmethod
    def obtener_ruta_segura(cls, doc) -> Path:
        from django.core.exceptions import SuspiciousFileOperation

        if not doc.archivo:
            raise FileNotFoundError("El documento no tiene un archivo asignado.")

        nombre_archivo = doc.archivo.name
        ruta_absoluta = Path(default_storage.path(nombre_archivo)).resolve()
        media_root = Path(settings.MEDIA_ROOT).resolve()

        try:
            ruta_absoluta.relative_to(media_root)
        except ValueError:
            raise SuspiciousFileOperation("Intento de acceso a archivo fuera del directorio autorizado.")

        if not ruta_absoluta.is_file():
            raise FileNotFoundError("El archivo físico no existe en el almacenamiento.")

        return ruta_absoluta
