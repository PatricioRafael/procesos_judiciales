from django.contrib.auth.models import User
from django.http import FileResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from catalogos.models import Categoria, EstadoProceso, Juzgado, Parte, TipoProceso
from core_api.permissions import EsAdminJuridicoOAdministrador, PermisoProceso, PermisoSubrecursoDeProceso
from procesos.services.pdf_service import PDFService, PDFValidationError, PDFDuplicateError
from core_api.serializers import (
    AccionFuturaSerializer,
    CategoriaSerializer,
    DocumentoProcesoSerializer,
    EstadoProcesoSerializer,
    HistorialEstadoSerializer,
    JuzgadoSerializer,
    ParteSerializer,
    ProcesoDetalleSerializer,
    ProcesoListaSerializer,
    TipoProcesoSerializer,
    UsuarioResumenSerializer,
)
from procesos.models import AccionFutura, DocumentoProceso, HistorialEstado, Proceso
from usuarios.models import es_admin_juridico, es_abogado


class CategoriaViewSet(viewsets.ModelViewSet):
    queryset = Categoria.objects.all()
    serializer_class = CategoriaSerializer
    permission_classes = [EsAdminJuridicoOAdministrador]


class TipoProcesoViewSet(viewsets.ModelViewSet):
    queryset = TipoProceso.objects.select_related("categoria").all()
    serializer_class = TipoProcesoSerializer
    permission_classes = [EsAdminJuridicoOAdministrador]
    filterset_fields = ["categoria"]


class JuzgadoViewSet(viewsets.ModelViewSet):
    queryset = Juzgado.objects.all()
    serializer_class = JuzgadoSerializer
    permission_classes = [EsAdminJuridicoOAdministrador]


class EstadoProcesoViewSet(viewsets.ModelViewSet):
    queryset = EstadoProceso.objects.all()
    serializer_class = EstadoProcesoSerializer
    permission_classes = [EsAdminJuridicoOAdministrador]


class ParteViewSet(viewsets.ModelViewSet):
    queryset = Parte.objects.all()
    serializer_class = ParteSerializer
    permission_classes = [EsAdminJuridicoOAdministrador]
    filterset_fields = ["tipo_persona"]
    search_fields = ["nombre"]


class AbogadoViewSet(viewsets.ReadOnlyModelViewSet):

    queryset = User.objects.filter(perfil__rol="ABOGADO", is_active=True).order_by("first_name", "last_name")
    serializer_class = UsuarioResumenSerializer


class ProcesoViewSet(viewsets.ModelViewSet):
    queryset = Proceso.objects.select_related(
        "categoria", "tipo_proceso", "juzgado", "estado_actual", "abogado_responsable"
    ).prefetch_related("partes__parte", "historial", "acciones_futuras", "documentos", "detalle_contrato")
    permission_classes = [PermisoProceso]
    filterset_fields = ["categoria", "estado_actual", "juzgado", "abogado_responsable", "activo"]
    search_fields = ["nro_correlativo", "nurej"]

    def get_serializer_class(self):
        if self.action == "list":
            return ProcesoListaSerializer
        return ProcesoDetalleSerializer

    def perform_create(self, serializer):
        user = self.request.user
        if es_abogado(user) and not es_admin_juridico(user):
            serializer.save(abogado_responsable=user)
        else:
            serializer.save()


class HistorialEstadoViewSet(viewsets.ModelViewSet):
    queryset = HistorialEstado.objects.select_related("proceso", "usuario", "estado_anterior", "estado_nuevo")
    serializer_class = HistorialEstadoSerializer
    permission_classes = [PermisoSubrecursoDeProceso]
    filterset_fields = ["proceso"]

    def perform_create(self, serializer):
        proceso = serializer.validated_data["proceso"]
        user = self.request.user
        if es_abogado(user) and not es_admin_juridico(user) and proceso.abogado_responsable_id != user.id:
            raise PermissionDenied("Solo el abogado responsable del proceso puede añadir historial.")
        historial = serializer.save(usuario=user)
        proceso.estado_actual = historial.estado_nuevo
        proceso.save(update_fields=["estado_actual", "actualizado_en"])


class AccionFuturaViewSet(viewsets.ModelViewSet):
    queryset = AccionFutura.objects.select_related("proceso", "responsable")
    serializer_class = AccionFuturaSerializer
    permission_classes = [PermisoSubrecursoDeProceso]
    filterset_fields = ["proceso", "completada"]


class DocumentoProcesoViewSet(viewsets.ModelViewSet):
    queryset = DocumentoProceso.objects.filter(estado="activo").select_related("proceso", "subido_por")
    serializer_class = DocumentoProcesoSerializer
    permission_classes = [PermisoSubrecursoDeProceso]
    filterset_fields = ["proceso"]

    def create(self, request, *args, **kwargs):
        archivo = request.FILES.get("archivo") or request.FILES.get("file") or request.FILES.get("documento")
        if not archivo:
            return Response(
                {"success": False, "error": "archivo_faltante", "message": "No se envió ningún archivo para subir."},
                status=status.HTTP_400_BAD_REQUEST
            )

        proceso_id = request.data.get("proceso") or request.data.get("proceso_id")
        if not proceso_id:
            return Response(
                {"success": False, "error": "proceso_faltante", "message": "Debes especificar el ID del proceso."},
                status=status.HTTP_400_BAD_REQUEST
            )

        proceso = Proceso.objects.filter(pk=proceso_id).first()
        if not proceso:
            return Response(
                {"success": False, "error": "proceso_no_encontrado", "message": f"El proceso con ID {proceso_id} no existe."},
                status=status.HTTP_404_NOT_FOUND
            )

        user = request.user
        puede = es_admin_juridico(user) or (es_abogado(user) and proceso.abogado_responsable_id == user.id)
        if not puede:
            return Response(
                {"success": False, "error": "permiso_denegado", "message": "No tienes permiso para subir documentos a este proceso."},
                status=status.HTTP_403_FORBIDDEN
            )

        nombre_descriptivo = request.data.get("nombre") or request.data.get("nombre_documento")
        permitir_duplicado = str(request.data.get("permitir_duplicado", "")).lower() in ["true", "1"]

        try:
            doc = PDFService.procesar_y_guardar_pdf(
                archivo=archivo,
                proceso=proceso,
                usuario=user,
                nombre_descriptivo=nombre_descriptivo,
                permitir_duplicado=permitir_duplicado
            )
            return Response(
                {
                    "success": True,
                    "message": "Archivo subido correctamente",
                    "documento": {
                        "id": doc.id,
                        "nombre": doc.nombre_documento,
                        "nombre_documento": doc.nombre_documento,
                        "nombre_original": doc.nombre_original,
                        "tipo": doc.mime_type,
                        "tamanio": doc.tamanio,
                        "fecha_subida": doc.fecha_subida.isoformat() if doc.fecha_subida else None,
                    }
                },
                status=status.HTTP_201_CREATED
            )
        except PDFDuplicateError as e:
            return Response(
                {
                    "success": False,
                    "error": "archivo_duplicado",
                    "message": e.message,
                    "documento_existente": {
                        "id": e.existing_doc.id,
                        "nombre": e.existing_doc.nombre_documento,
                        "fecha_subida": e.existing_doc.fecha_subida.isoformat() if e.existing_doc.fecha_subida else None,
                    } if e.existing_doc else None
                },
                status=status.HTTP_409_CONFLICT
            )
        except PDFValidationError as e:
            return Response(
                {"success": False, "error": e.code, "message": e.message},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception:
            return Response(
                {"success": False, "error": "error_servidor", "message": "Ocurrió un error inesperado al almacenar el archivo."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=True, methods=["get"], url_path="download")
    def download(self, request, pk=None):
        doc = self.get_object()

        try:
            ruta_absoluta = PDFService.obtener_ruta_segura(doc)
            archivo_handle = open(ruta_absoluta, "rb")
        except FileNotFoundError:
            return Response(
                {"success": False, "error": "archivo_no_encontrado", "message": "El archivo físico no se encuentra en el servidor."},
                status=status.HTTP_404_NOT_FOUND
            )
        except Exception:
            return Response(
                {"success": False, "error": "acceso_invalido", "message": "No fue posible acceder al archivo solicitado."},
                status=status.HTTP_400_BAD_REQUEST
            )

        nombre_descarga = doc.nombre_descarga
        response = FileResponse(archivo_handle, content_type="application/pdf", as_attachment=True, filename=nombre_descarga)
        response["Content-Disposition"] = f'attachment; filename="{nombre_descarga}"'
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @action(detail=True, methods=["post", "patch"], url_path="renombrar")
    def renombrar(self, request, pk=None):
        doc = self.get_object()
        nuevo_nombre = request.data.get("nombre") or request.data.get("nombre_documento")
        if not nuevo_nombre or not str(nuevo_nombre).strip():
            return Response(
                {"success": False, "error": "nombre_invalido", "message": "Debes proporcionar un nombre descriptivo válido."},
                status=status.HTTP_400_BAD_REQUEST
            )

        nombre_sanitizado = PDFService.sanitizar_nombre(nuevo_nombre)
        doc.nombre_documento = nombre_sanitizado
        doc.descripcion = f"{nombre_sanitizado}.pdf" if not nombre_sanitizado.lower().endswith(".pdf") else nombre_sanitizado
        doc.save(update_fields=["nombre_documento", "descripcion", "fecha_actualizacion"])

        return Response({
            "success": True,
            "message": "Documento renombrado correctamente",
            "documento": {
                "id": doc.id,
                "nombre": doc.nombre_documento,
                "nombre_documento": doc.nombre_documento,
                "fecha_actualizacion": doc.fecha_actualizacion.isoformat() if doc.fecha_actualizacion else None,
            }
        })