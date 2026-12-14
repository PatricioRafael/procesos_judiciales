from datetime import date, timedelta
from django.db.models import Count, Q

DIAS_AVISO = 7


def _clasificar(fecha_limite, hoy):
    dias = (fecha_limite - hoy).days
    if dias < 0:
        return "vencido", f"Venció hace {abs(dias)} día{'s' if abs(dias) != 1 else ''}"
    if dias == 0:
        return "hoy", "Vence hoy"
    if dias == 1:
        return "urgente", "Vence mañana"
    if dias <= 3:
        return "urgente", f"Vence en {dias} días"
    return "proximo", f"Vence en {dias} días"


def notificaciones(request):
    if not request.user.is_authenticated or getattr(request, "acceso_pendiente", False):
        return {}

    from procesos.models import AccionFutura
    from procesos.acceso import eventos_visibles, procesos_visibles

    hoy = date.today()
    limite = hoy + timedelta(days=DIAS_AVISO)
    items = []

    acciones = AccionFutura.objects.filter(
        proceso__in=procesos_visibles(request.user), completada=False, fecha_limite__isnull=False, fecha_limite__lte=limite
    ).select_related("proceso")
    urgencia = hoy + timedelta(days=3)
    resumen_tareas = acciones.aggregate(total=Count("pk"), urgentes=Count("pk", filter=Q(fecha_limite__lte=urgencia)))
    for a in acciones.order_by("fecha_limite", "pk")[:10]:
        tipo, texto_urgencia = _clasificar(a.fecha_limite, hoy)
        items.append({
            "texto": a.descripcion,
            "categoria": "Tarea",
            "tipo": tipo,
            "urgencia_texto": texto_urgencia,
            "fecha": a.fecha_limite,
            "proceso": a.proceso,
        })

    eventos = eventos_visibles(request.user).filter(fecha__lte=limite, fecha__gte=hoy - timedelta(days=1)).select_related("proceso")
    resumen_eventos = eventos.aggregate(total=Count("pk"), urgentes=Count("pk", filter=Q(fecha__lte=urgencia)))
    for e in eventos.order_by("fecha", "hora", "pk")[:10]:
        tipo, texto_urgencia = _clasificar(e.fecha, hoy)
        items.append({
            "texto": e.titulo,
            "categoria": e.get_tipo_display(),
            "tipo": tipo,
            "urgencia_texto": texto_urgencia,
            "fecha": e.fecha,
            "proceso": e.proceso,
        })

    orden_urgencia = {"vencido": 0, "hoy": 1, "urgente": 2, "proximo": 3}
    items.sort(key=lambda x: (orden_urgencia[x["tipo"]], x["fecha"]))


    return {
        "notificaciones_lista": items[:10],
        "notificaciones_total": resumen_tareas["total"] + resumen_eventos["total"],
        "notificaciones_urgentes": resumen_tareas["urgentes"] + resumen_eventos["urgentes"],
    }