from django.contrib import admin

from common.mixins import JuridicoAdminPermissionMixin
from procesos.models import (
    AccionFutura,
    DetalleContrato,
    DocumentoProceso,
    Evento,
    HistorialEstado,
    Proceso,
    ProcesoParte,
)


class ProcesoParteInline(admin.TabularInline):
    model = ProcesoParte
    extra = 1
    autocomplete_fields = ["parte"]


class DetalleContratoInline(admin.StackedInline):
    model = DetalleContrato
    can_delete = False


class HistorialEstadoInline(admin.TabularInline):
    model = HistorialEstado
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    extra = 0
    fields = ("estado_anterior", "estado_nuevo", "fecha_modificacion", "observacion", "usuario")
    readonly_fields = ("usuario",)


class AccionFuturaInline(admin.TabularInline):
    model = AccionFutura
    extra = 0


@admin.register(Proceso)
class ProcesoAdmin(JuridicoAdminPermissionMixin, admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return ("nro_correlativo", "categoria", "estado_actual") if obj else ("nro_correlativo",)

    def save_model(self, request, obj, form, change):
        if not change:
            from procesos.services.integridad import siguiente_correlativo
            obj.nro_correlativo = siguiente_correlativo(obj.categoria)
        super().save_model(request, obj, form, change)

    list_display = (
        "nro_correlativo",
        "categoria",
        "nurej",
        "juzgado",
        "estado_actual",
        "abogado_responsable",
        "activo",
    )
    list_filter = ("categoria", "estado_actual", "juzgado", "activo")
    search_fields = ("nro_correlativo", "nurej")
    autocomplete_fields = ["juzgado", "tipo_proceso"]
    inlines = [ProcesoParteInline, DetalleContratoInline, HistorialEstadoInline, AccionFuturaInline]


@admin.register(DocumentoProceso)
class DocumentoProcesoAdmin(JuridicoAdminPermissionMixin, admin.ModelAdmin):
    # Las escrituras pasan por el servicio del expediente.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    exclude = ("archivo", "ruta_archivo", "nombre_archivo_fisico")

    list_display = ("proceso", "nombre_documento", "nombre_original", "estado", "subido_por", "fecha_subida")
    list_filter = ("estado",)
    search_fields = ("nombre_documento", "nombre_original", "uuid")

@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = ("titulo", "tipo", "fecha", "hora", "proceso")
    list_filter = ("tipo",)