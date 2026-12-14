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
    """La sesión parcial de un administrador solo permite verificar TOTP o salir."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings
        from django.http import HttpResponseForbidden
        from django.shortcuts import redirect
        from django.urls import reverse
        from usuarios.models import es_admin_juridico, es_abogado

        user = request.user
        if user.is_authenticated and request.path_info != reverse("logout"):
            if not (es_admin_juridico(user) or es_abogado(user)):
                return HttpResponseForbidden("Perfil sin acceso.")
            if (settings.REQUIRE_ADMIN_OTP and (user.is_staff or es_admin_juridico(user))
                    and not user.is_verified() and request.path_info != reverse("verificar_otp")):
                if request.path_info.startswith("/api/"):
                    return HttpResponseForbidden("Segundo factor requerido.")
                return redirect("verificar_otp")
        return self.get_response(request)
