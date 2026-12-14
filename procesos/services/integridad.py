from django.db.models import Max
from django.db.models.functions import Cast
from django.db import connection, models, transaction

from catalogos.models import Categoria
from procesos.models import HistorialEstado, Proceso


def siguiente_correlativo(categoria):
    """El llamador mantiene abierta la transacción hasta insertar el expediente."""
    if not connection.in_atomic_block:
        raise transaction.TransactionManagementError("La numeración y el alta deben compartir una transacción.")
    Categoria.objects.select_for_update().get(pk=categoria.pk)
    ultimo = Proceso.objects.filter(
        categoria=categoria, nro_correlativo__regex=r"^[0-9]+$"
    ).aggregate(n=Max(Cast("nro_correlativo", models.DecimalField(max_digits=20, decimal_places=0))))["n"]
    return str(int(ultimo or 0) + 1)


def registrar_cambio(proceso, anterior, usuario):
    if proceso.estado_actual_id != anterior.pk:
        HistorialEstado.objects.create(
            proceso=proceso, usuario=usuario, estado_anterior=anterior,
            estado_nuevo=proceso.estado_actual, observacion="Edición de expediente",
        )
