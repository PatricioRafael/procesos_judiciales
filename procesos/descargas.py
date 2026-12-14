from contextlib import ExitStack

from django.http import FileResponse

from procesos.services.pdf_service import PDFService
from usuarios.auditoria import registrar


def descargar_pdf(documento, accion):
    """El llamador autoriza. FileResponse asume el cierre solo al completar la auditoría."""
    ruta = PDFService.obtener_ruta_segura(documento)
    with ExitStack() as pila:
        archivo = pila.enter_context(open(ruta, "rb"))
        respuesta = FileResponse(archivo, content_type="application/pdf", as_attachment=True,
                                 filename=documento.nombre_descarga)
        respuesta["X-Content-Type-Options"] = "nosniff"
        registrar(accion, "Documentos", {"documento": documento.pk})
        pila.pop_all()
        return respuesta
