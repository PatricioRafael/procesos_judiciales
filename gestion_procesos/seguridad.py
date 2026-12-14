"""Controles HTTP y alertas de producción sin contenido de expedientes."""
import logging
from time import time

from django.conf import settings
from django.core.mail import mail_admins
from django.utils.cache import add_never_cache_headers


class RespuestaPrivadaMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # WhiteNoise responde antes de este middleware. El resto puede contener
        # datos judiciales, tokens de formularios o un nonce de un solo uso.
        add_never_cache_headers(response)
        response["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response


class InactividadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.contrib.auth import logout

        limite = settings.SESSION_IDLE_TIMEOUT
        if limite and request.user.is_authenticated:
            ahora = int(time())
            anterior = request.session.get("ultima_actividad")
            if anterior is None or not 0 <= ahora - anterior < limite:
                logout(request)
            else:
                request.session["ultima_actividad"] = ahora
        return self.get_response(request)


class FormatoSeguro(logging.Formatter):
    """Lista cerrada de metadatos. No serializa argumentos, trazas ni la URL."""
    def format(self, record):
        request = getattr(record, "request", None)
        vista = getattr(getattr(request, "resolver_match", None), "view_name", None)
        tipo = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else "-"
        return (
            f"{self.formatTime(record)} {record.levelname} {record.name} "
            f"vista={vista or '-'} estado={getattr(record, 'status_code', '-')} tipo={tipo}"
        )


class AlertaSegura(logging.Handler):
    def emit(self, record):
        if settings.ADMINS:
            mail_admins("Error en el sistema judicial", self.format(record), fail_silently=True)
