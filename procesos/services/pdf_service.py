import os
import re
import uuid
import hashlib
from pathlib import Path
from django.conf import settings
from django.utils import timezone
from django.core.files.storage import default_storage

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
    def procesar_y_guardar_pdf(cls, archivo, proceso, usuario, nombre_descriptivo=None, permitir_duplicado=False):
        from procesos.models import DocumentoProceso

        cls.validar_archivo_pdf(archivo)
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
        return doc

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
