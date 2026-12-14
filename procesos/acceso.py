"""Alcance compartido por la web, notificaciones y REST."""
from django.core.exceptions import PermissionDenied
from django.db.models import Q

from catalogos.models import Parte
from procesos.models import Evento, Proceso
from usuarios.models import es_admin_juridico, es_abogado


def procesos_visibles(user):
    if es_admin_juridico(user):
        return Proceso.objects.all()
    if es_abogado(user):
        return Proceso.objects.filter(abogado_responsable=user)
    raise PermissionDenied


def eventos_visibles(user):
    if es_admin_juridico(user):
        return Evento.objects.all()
    return Evento.objects.filter(
        Q(proceso__in=procesos_visibles(user)) | Q(proceso=None, creado_por=user)
    )


def partes_visibles(user):
    if es_admin_juridico(user):
        return Parte.objects.all()
    return Parte.objects.filter(procesos__proceso__in=procesos_visibles(user)).distinct()
