from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from .models import EstadoAcceso


def revocar(usuario_id, *, temporal=False):
    cambios = {"revision": uuid4()}
    if temporal:
        cambios["clave_temporal_hasta"] = timezone.now() + timedelta(hours=24)
    EstadoAcceso.objects.update_or_create(usuario_id=usuario_id, defaults=cambios)


def vencida(estado):
    return estado.clave_temporal_hasta is not None and timezone.now() >= estado.clave_temporal_hasta
