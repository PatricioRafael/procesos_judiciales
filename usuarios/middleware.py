import threading

_local = threading.local()


def get_current_request():
    return getattr(_local, "request", None)


def get_client_ip(request):
    if not request:
        return None
    from django.conf import settings
    forwarded = settings.TRUST_TLS_PROXY and request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


class RequestActualMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.request = request
        try:
            response = self.get_response(request)
        finally:
            _local.request = None
        return response


class ControlInstitucionalMiddleware:
    """Validación común para HTML, Django Admin y API."""

    def process_view(self, request, view_func, view_args, view_kwargs):
        from django.http import HttpResponseForbidden

        if (request.resolver_match.app_name == "admin" and request.user.is_authenticated
                and not request.user.is_superuser):
            return HttpResponseForbidden("Administración técnica restringida.")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.contrib.auth import logout
        from usuarios.acceso import vencida
        from usuarios.models import EstadoAcceso
        from django.http import HttpResponseForbidden
        from django.shortcuts import redirect
        from django.urls import reverse
        from usuarios.models import es_admin_juridico, es_abogado

        user = request.user
        if user.is_authenticated and request.path_info != reverse("logout"):
            if not (es_admin_juridico(user) or es_abogado(user)):
                return HttpResponseForbidden("Perfil sin acceso.")
            estado = EstadoAcceso.objects.filter(usuario=user).first()
            if (not estado or str(estado.revision) != request.session.get("revision_acceso_v2")
                    or vencida(estado)):
                logout(request)
                if request.path_info.startswith("/api/"):
                    return HttpResponseForbidden("Sesión vencida.")
                return redirect("login")
            request.acceso_pendiente = bool(estado.clave_temporal_hasta)
            if (request.acceso_pendiente
                    and request.path_info != reverse("cambiar_clave")):
                if request.path_info.startswith("/api/"):
                    return HttpResponseForbidden("Cambio de contraseña requerido.")
                return redirect("cambiar_clave")
        return self.get_response(request)
