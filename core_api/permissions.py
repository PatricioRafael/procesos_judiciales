from rest_framework.permissions import BasePermission, SAFE_METHODS
from usuarios.models import es_admin_juridico, es_abogado


class PerfilActivo(BasePermission):
    def has_permission(self, request, view):
        return es_admin_juridico(request.user) or es_abogado(request.user)


class EsAdminJuridicoOAdministrador(PerfilActivo):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return super().has_permission(request, view)
        return es_admin_juridico(request.user)


class PermisoProceso(PerfilActivo):
    def has_object_permission(self, request, view, obj):
        proceso = getattr(obj, "proceso", obj)
        return es_admin_juridico(request.user) or (
            es_abogado(request.user) and proceso.abogado_responsable_id == request.user.pk
        )
