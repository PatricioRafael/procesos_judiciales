from django.contrib import messages
from django.db import transaction
from django.views.decorators.debug import sensitive_post_parameters
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView
from django.contrib.auth import logout
from usuarios.forms import IngresoInstitucional, CambioClaveForm
from usuarios.models import EstadoAcceso
from django.shortcuts import get_object_or_404, redirect, render
from django.views.generic import View

from usuarios.forms import ResetearPasswordForm, UsuarioCreateForm, UsuarioUpdateForm
from usuarios.models import Perfil, RegistroAuditoria


class SoloAdministradorMixin(UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_superuser

    def handle_no_permission(self):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied("Solo el administrador puede gestionar usuarios.")


class UsuarioListView(SoloAdministradorMixin, View):
    def get(self, request):
        from django.db.models import Q

        filtro = request.GET.get("filtro", "todos")
        q = request.GET.get("q", "").strip()

        usuarios = User.objects.select_related("perfil").order_by("username")
        if filtro == "abogados":
            usuarios = usuarios.filter(perfil__rol=Perfil.Rol.ABOGADO)
        elif filtro == "admin":
            usuarios = usuarios.filter(Q(perfil__rol=Perfil.Rol.ADMIN) | Q(is_superuser=True))

        if q:
            usuarios = usuarios.filter(
                Q(username__icontains=q)
                | Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
                | Q(email__icontains=q)
            )

        contexto = {
            "usuarios": usuarios,
            "filtro": filtro,
            "q": q,
            "total_usuarios": User.objects.count(),
            "activos_ahora": User.objects.filter(is_active=True).count(),
            "roles_definidos": len(Perfil.Rol.choices) + 1,  # + Administrador
            "ultima_auditoria": RegistroAuditoria.objects.first(),
            "actividad_reciente": RegistroAuditoria.objects.filter(modulo="User Management")[:5],
        }
        return render(request, "usuarios/lista.html", contexto)


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class UsuarioCreateView(SoloAdministradorMixin, View):
    def get(self, request):
        return render(request, "usuarios/formulario.html", {"form": UsuarioCreateForm(), "modo": "crear"})

    @transaction.atomic
    def post(self, request):
        form = UsuarioCreateForm(request.POST)
        if form.is_valid():
            datos = form.cleaned_data
            user = User.objects.create_user(
                username=datos["username"], email=datos["email"],
                password=datos["password"], first_name=datos["first_name"], last_name=datos["last_name"],
            )
            user.perfil.rol = datos["rol"]
            user.perfil.save()
            messages.success(request, f"Usuario {user.username} creado correctamente.")
            return redirect("usuarios:lista")
        return render(request, "usuarios/formulario.html", {"form": form, "modo": "crear"})


class UsuarioUpdateView(SoloAdministradorMixin, View):
    def get(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        rol_actual = getattr(getattr(user, "perfil", None), "rol", Perfil.Rol.ADMIN if user.is_superuser else Perfil.Rol.ABOGADO)
        form = UsuarioUpdateForm(
            initial={
                "username": user.username,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "email": user.email,
                "rol": rol_actual,
                "is_active": user.is_active,
            },
            user_instance=user,
        )
        return render(request, "usuarios/formulario.html", {"form": form, "modo": "editar", "usuario_editado": user})

    @transaction.atomic
    def post(self, request, pk):
        user = get_object_or_404(User.objects.select_for_update(), pk=pk)
        form = UsuarioUpdateForm(request.POST, user_instance=user)
        if form.is_valid():
            datos = form.cleaned_data
            if user == request.user and not datos["is_active"]:
                form.add_error("is_active", "No puedes desactivar tu propia cuenta.")
                return render(request, "usuarios/formulario.html",
                              {"form": form, "modo": "editar", "usuario_editado": user})
            old_username = user.username
            new_username = datos["username"]

            user.username = new_username
            user.first_name = datos["first_name"]
            user.last_name = datos["last_name"]
            user.email = datos["email"]
            user.is_active = datos["is_active"]
            user.save()

            if hasattr(user, "perfil") and user.perfil.rol != datos["rol"]:
                user.perfil.rol = datos["rol"]
                user.perfil.save()
            elif not user.is_superuser and not hasattr(user, "perfil"):
                Perfil.objects.create(usuario=user, rol=datos["rol"])

            from usuarios.auditoria import registrar
            detalle_audit = {
                "usuario_id": user.id,
                "nombre_completo": user.get_full_name(),
                "rol": datos["rol"],
            }
            if old_username != new_username:
                detalle_audit["username_anterior"] = old_username
                detalle_audit["username_nuevo"] = new_username

            registrar("Usuario actualizado", modulo="User Management", detalle=detalle_audit)
            messages.success(request, f"Usuario '{user.username}' actualizado correctamente.")
            return redirect("usuarios:lista")
        return render(request, "usuarios/formulario.html", {"form": form, "modo": "editar", "usuario_editado": user})


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class ResetearPasswordView(SoloAdministradorMixin, View):
    def get(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        if user == request.user:
            return redirect("cambiar_clave")
        return render(request, "usuarios/resetear_password.html", {"form": ResetearPasswordForm(), "usuario_editado": user})

    @transaction.atomic
    def post(self, request, pk):
        user = get_object_or_404(User.objects.select_for_update(), pk=pk)
        if user == request.user:
            return redirect("cambiar_clave")
        form = ResetearPasswordForm(request.POST, user_instance=user)
        if form.is_valid():
            user.set_password(form.cleaned_data["password"])
            user.save()
            messages.success(request, f"Contraseña de {user.username} restablecida.")
            return redirect("usuarios:lista")
        return render(request, "usuarios/resetear_password.html", {"form": form, "usuario_editado": user})


class ToggleActivoView(SoloAdministradorMixin, View):
    @transaction.atomic
    def post(self, request, pk):
        user = get_object_or_404(User.objects.select_for_update(), pk=pk)
        if user == request.user:
            messages.error(request, "No puedes desactivar tu propia cuenta de administrador.")
            return redirect("usuarios:lista")
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        messages.success(request, f"Usuario {user.username} {'activado' if user.is_active else 'desactivado'}.")
        return redirect("usuarios:lista")


class AuditoriaListView(SoloAdministradorMixin, View):
    def get(self, request):
        qs = RegistroAuditoria.objects.select_related("usuario").all()

        usuario_id = request.GET.get("usuario")
        accion = request.GET.get("accion")
        desde = request.GET.get("desde")
        hasta = request.GET.get("hasta")

        if usuario_id:
            qs = qs.filter(usuario_id=usuario_id)
        if accion:
            qs = qs.filter(accion__icontains=accion)
        if desde:
            qs = qs.filter(creado_en__date__gte=desde)
        if hasta:
            qs = qs.filter(creado_en__date__lte=hasta)

        from django.core.paginator import Paginator
        paginator = Paginator(qs, 25)
        pagina = paginator.get_page(request.GET.get("page"))

        contexto = {
            "registros": pagina,
            "usuarios": User.objects.filter(
                id__in=RegistroAuditoria.objects.exclude(usuario__isnull=True).values_list("usuario_id", flat=True).distinct()
            ),
            "acciones_distintas": RegistroAuditoria.objects.order_by("accion").values_list("accion", flat=True).distinct(),
        }
        return render(request, "usuarios/auditoria.html", contexto)


@login_required
def exportar_auditoria_csv(request):
    if not request.user.is_superuser:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied("Solo el administrador puede exportar registros de auditoría.")

    import csv
    from django.http import HttpResponse

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="auditoria.csv"'
    writer = csv.writer(response)
    writer.writerow(["Fecha", "Usuario", "Acción", "Módulo", "IP", "Estado", "Detalle"])
    for r in RegistroAuditoria.objects.all():
        writer.writerow([r.creado_en.strftime("%d/%m/%Y %H:%M"), r.usuario_texto, r.accion, r.modulo, r.ip_address or "", r.estado, r.detalle])
    return response


class LoginPersonalizadoView(LoginView):
    authentication_form = IngresoInstitucional
    template_name = "registration/login.html"

    def form_valid(self, form):
        recordarme = self.request.POST.get("recordarme")
        if recordarme:
            self.request.session.set_expiry(60 * 60 * 24 * 14)
        else:
            self.request.session.set_expiry(0)
        return super().form_valid(form)


@login_required
@sensitive_post_parameters("token")
def verificar_otp(request):
    from django_otp import login, verify_token
    from django_otp.plugins.otp_totp.models import TOTPDevice
    from usuarios.auditoria import registrar

    dispositivo = TOTPDevice.objects.filter(user=request.user, confirmed=True).first()
    if request.method == "POST":
        token = request.POST.get("token", "").strip()
        if dispositivo and len(token) == dispositivo.digits and token.isascii() and token.isdigit():
            verificado = verify_token(request.user, dispositivo.persistent_id, token)
            if verificado:
                request.session.cycle_key()
                login(request, verificado)
                registrar("Segundo factor verificado", "Acceso")
                return redirect("procesos:dashboard")
        registrar("Segundo factor rechazado", "Acceso", estado=RegistroAuditoria.Estado.FALLO)
    return render(request, "registration/otp.html", {
        "dispositivo": bool(dispositivo), "error": request.method == "POST",
    })


@login_required
@sensitive_post_parameters()
@transaction.atomic
def cambiar_clave(request):
    from uuid import uuid4
    from usuarios.auditoria import registrar
    from usuarios.acceso import vencida

    user = get_object_or_404(User.objects.select_for_update(), pk=request.user.pk, is_active=True)
    estado = EstadoAcceso.objects.select_for_update().get(usuario=user)
    if vencida(estado) or str(estado.revision) != request.session.get("revision_acceso"):
        logout(request)
        return redirect("login")
    form = CambioClaveForm(user, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.save()
        estado.clave_temporal_hasta = None
        estado.revision = uuid4()
        estado.save(update_fields=["clave_temporal_hasta", "revision"])
        registrar("Contraseña cambiada", "Acceso")
        logout(request)
        return redirect("login")
    return render(request, "registration/cambiar_clave.html", {
        "form": form, "temporal": bool(estado.clave_temporal_hasta),
    })
