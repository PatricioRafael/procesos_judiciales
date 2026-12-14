from django.contrib.auth.models import User
from django.http import FileResponse
from django_filters.rest_framework import DjangoFilterBackend
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from procesos.acceso import procesos_visibles, partes_visibles
from procesos.services.integridad import siguiente_correlativo, registrar_cambio
from usuarios.auditoria import registrar
from rest_framework import status, viewsets, mixins
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from catalogos.models import Categoria, EstadoProceso, Juzgado, Parte, TipoProceso
from core_api.permissions import EsAdminJuridicoOAdministrador, PermisoProceso, PerfilActivo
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
    def get_queryset(self):
        return partes_visibles(self.request.user)


    queryset = Parte.objects.all()
    serializer_class = ParteSerializer
    permission_classes = [EsAdminJuridicoOAdministrador]
    filterset_fields = ["tipo_persona"]
    search_fields = ["nombre"]


class AbogadoViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [PerfilActivo]

    queryset = User.objects.filter(perfil__rol="ABOGADO", perfil__activo=True, is_active=True).order_by("first_name", "last_name")
    serializer_class = UsuarioResumenSerializer


class ProcesoViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "head", "options", "post", "put", "patch"]

    def get_queryset(self):
        qs = super().get_queryset().filter(pk__in=procesos_visibles(self.request.user))
        if self.action == "list":
            return qs.order_by("-creado_en", "-pk")
        qs = qs.select_related("tipo_proceso", "detalle_contrato").prefetch_related(
            "partes__parte",
            Prefetch("historial", queryset=HistorialEstado.objects.select_related("estado_nuevo", "usuario")),
            Prefetch("acciones_futuras", queryset=AccionFutura.objects.select_related("responsable")),
            Prefetch("documentos", queryset=DocumentoProceso.objects.filter(estado="activo")),
        )
        if self.action in ("update", "partial_update"):
            return qs.select_for_update(of=("self",))
        return qs

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        anterior = serializer.instance.estado_actual
        proceso = serializer.save()
        registrar_cambio(proceso, anterior, self.request.user)


    queryset = Proceso.objects.select_related(
        "categoria", "juzgado", "estado_actual", "abogado_responsable"
    )
    permission_classes = [PermisoProceso]
    filterset_fields = ["categoria", "estado_actual", "juzgado", "abogado_responsable", "activo"]
    search_fields = ["nro_correlativo", "nurej"]

    def get_serializer_class(self):
        if self.action == "list":
            return ProcesoListaSerializer
        return ProcesoDetalleSerializer

    @transaction.atomic
    def perform_create(self, serializer):
        user = self.request.user
        kwargs = {"nro_correlativo": siguiente_correlativo(serializer.validated_data["categoria"])}
        if not es_admin_juridico(user):
            kwargs["abogado_responsable"] = user
        serializer.save(**kwargs)


class FiltroDeExpediente(DjangoFilterBackend):
    def get_filterset(self, request, queryset, view):
        filtros = super().get_filterset(request, queryset, view)
        if filtros and "proceso" in filtros.filters:
            filtros.filters["proceso"].queryset = procesos_visibles(request.user)
        return filtros


class SubrecursoViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    filter_backends = [FiltroDeExpediente]
    permission_classes = [PermisoProceso]
    http_method_names = ["get", "head", "options", "post"]

    def get_queryset(self):
        return super().get_queryset().filter(proceso__in=procesos_visibles(self.request.user))

    def proceso_autorizado(self, pk):
        return get_object_or_404(procesos_visibles(self.request.user).select_for_update(), pk=pk)


class HistorialEstadoViewSet(SubrecursoViewSet):
    queryset = HistorialEstado.objects.select_related("proceso", "usuario", "estado_anterior", "estado_nuevo")
    serializer_class = HistorialEstadoSerializer
    filterset_fields = ["proceso"]

    @transaction.atomic
    def perform_create(self, serializer):
        proceso = self.proceso_autorizado(serializer.validated_data["proceso"].pk)
        historial = serializer.save(usuario=self.request.user, estado_anterior=proceso.estado_actual)
        proceso.estado_actual = historial.estado_nuevo
        proceso.save(update_fields=["estado_actual", "actualizado_en"])


class AccionFuturaViewSet(mixins.UpdateModelMixin, SubrecursoViewSet):
    http_method_names = [*SubrecursoViewSet.http_method_names, "patch", "put"]

    @transaction.atomic
    def perform_create(self, serializer):
        self.proceso_autorizado(serializer.validated_data["proceso"].pk)
        if es_admin_juridico(self.request.user):
            serializer.save()
        else:
            serializer.save(responsable=self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        proceso = self.proceso_autorizado(serializer.instance.proceso_id)
        if serializer.validated_data.get("proceso", proceso) != proceso:
            raise PermissionDenied("No se permite trasladar tareas entre procesos.")
        serializer.save()


    queryset = AccionFutura.objects.select_related("proceso", "responsable")
    serializer_class = AccionFuturaSerializer
    filterset_fields = ["proceso", "completada"]


class DocumentoProcesoViewSet(SubrecursoViewSet):
    http_method_names = [*SubrecursoViewSet.http_method_names, "patch"]

    queryset = DocumentoProceso.objects.filter(estado="activo").select_related("proceso", "subido_por")
    serializer_class = DocumentoProcesoSerializer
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

        if not str(proceso_id).isascii() or not str(proceso_id).isdigit() or len(str(proceso_id)) > 18:
            return Response({"error": "proceso_invalido"}, status=400)
        proceso = procesos_visibles(request.user).filter(pk=proceso_id).first()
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
        permitir_duplicado = es_admin_juridico(user) and str(request.data.get("permitir_duplicado", "")).lower() in ["true", "1"]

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
        registrar("Descarga API", "Documentos", {"documento": doc.pk})
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @action(detail=True, methods=["post", "patch"], url_path="renombrar")
    @transaction.atomic
    def renombrar(self, request, pk=None):
        doc = self.get_object()
        self.proceso_autorizado(doc.proceso_id)
        doc = get_object_or_404(DocumentoProceso.objects.select_for_update(), pk=doc.pk, estado="activo")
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

        registrar("Documento renombrado API", "Documentos", {"documento": doc.pk})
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