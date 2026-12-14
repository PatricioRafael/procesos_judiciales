from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import User
from django.contrib.admin.forms import AdminAuthenticationForm

from usuarios.forms import IngresoInstitucional

from usuarios.models import Perfil, RegistroAuditoria


class IngresoTecnico(AdminAuthenticationForm, IngresoInstitucional):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser:
            raise self.get_invalid_login_error()


admin.site.login_form = IngresoTecnico


class PerfilInline(admin.StackedInline):
    model = Perfil
    can_delete = False
    fk_name = "usuario"


class UserAdmin(DjangoUserAdmin):
    def get_readonly_fields(self, request, obj=None):
        campos = super().get_readonly_fields(request, obj)
        if obj and obj.pk == request.user.pk:
            return (*campos, "is_active", "is_staff", "is_superuser")
        return campos

    def has_delete_permission(self, request, obj=None):
        # La baja es lógica para preservar los vínculos históricos.
        return False

    inlines = (PerfilInline,)
    list_display = ("username", "get_full_name", "email", "get_rol", "is_active", "is_superuser")

    @admin.display(description="Rol")
    def get_rol(self, obj):
        if obj.is_superuser:
            return "Administrador"
        return getattr(getattr(obj, "perfil", None), "get_rol_display", lambda: "-")()

    def get_inline_instances(self, request, obj=None):
        if obj is None:
            return []
        return super().get_inline_instances(request, obj)

    def has_module_permission(self, request):
        return request.user.is_superuser


admin.site.unregister(User)
admin.site.register(User, UserAdmin)

@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "usuario_texto", "accion", "modulo", "ip_address", "estado")
    list_filter = ("estado", "modulo")
    search_fields = ("usuario_texto", "accion", "ip_address")
    readonly_fields = [f.name for f in RegistroAuditoria._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False