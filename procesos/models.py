import uuid
from django.conf import settings
from django.db import models
from django.urls import reverse

from catalogos.models import Categoria, EstadoProceso, Juzgado, Parte, TipoProceso


class Proceso(models.Model):
    nro_correlativo = models.CharField(
        max_length=20, help_text="Correlativo dentro de su categoria, tal como en el Excel (Nº)"
    )
    nurej = models.CharField(max_length=50, blank=True, null=True, unique=True)

    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name="procesos")
    tipo_proceso = models.ForeignKey(
        TipoProceso, on_delete=models.PROTECT, related_name="procesos", null=True, blank=True
    )
    juzgado = models.ForeignKey(Juzgado, on_delete=models.PROTECT, related_name="procesos")
    estado_actual = models.ForeignKey(EstadoProceso, on_delete=models.PROTECT, related_name="procesos")

    abogado_responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="procesos_asignados",
    )

    fecha_registro = models.DateField(null=True, blank=True, help_text="Fecha de la demanda/acción, si se conoce")
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Proceso"
        verbose_name_plural = "Procesos"
        ordering = ["-creado_en"]
        indexes = [
            models.Index(fields=["categoria", "estado_actual"]),
            models.Index(fields=["-actualizado_en", "-id"], name="proc_actualizado_id"),
            models.Index(fields=["abogado_responsable", "-actualizado_en", "-id"], name="proc_abogado_actualizado"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["categoria", "nro_correlativo"], name="proceso_correlativo_categoria")
        ]

    def __str__(self):
        return f"[{self.categoria.nombre} #{self.nro_correlativo}] {self.nurej or 's/n'}"

    def get_absolute_url(self):
        return reverse("procesos:detalle", args=[self.pk])

    @property
    def partes_activas(self):
        return self.partes.filter(rol=ProcesoParte.Rol.ACTIVA)

    @property
    def partes_pasivas(self):
        return self.partes.filter(rol=ProcesoParte.Rol.PASIVA)
    
    @property
    def primera_activa(self):
        return next((p for p in self.partes.all() if p.rol == ProcesoParte.Rol.ACTIVA), None)

    @property
    def primera_pasiva(self):
        return next((p for p in self.partes.all() if p.rol == ProcesoParte.Rol.PASIVA), None)

    @property
    def abogado_a_cargo(self):
        if self.abogado_responsable:
            return self.abogado_responsable.get_full_name() or self.abogado_responsable.username
        return None

class ProcesoParte(models.Model):

    class Rol(models.TextChoices):
        ACTIVA = "ACTIVA",
        PASIVA = "PASIVA",

    proceso = models.ForeignKey(Proceso, on_delete=models.CASCADE, related_name="partes")
    parte = models.ForeignKey(Parte, on_delete=models.PROTECT, related_name="procesos")
    rol = models.CharField(max_length=10, choices=Rol.choices)

    class Meta:
        verbose_name = "Parte del proceso"
        verbose_name_plural = "Partes del proceso"
        unique_together = ("proceso", "parte", "rol")
        constraints = [
            models.CheckConstraint(condition=models.Q(rol__in=["ACTIVA", "PASIVA"]), name="parte_rol_valido")
        ]

    def __str__(self):
        return f"{self.parte.nombre} ({self.get_rol_display()})"


class DetalleContrato(models.Model):

    proceso = models.OneToOneField(Proceso, on_delete=models.CASCADE, primary_key=True, related_name="detalle_contrato")
    proyecto = models.CharField(max_length=500, blank=True)
    nro_contrato = models.CharField(max_length=100, blank=True)
    fecha_contrato = models.DateField(null=True, blank=True)
    motivo_demanda = models.TextField(blank=True)

    class Meta:
        verbose_name = "Detalle de contrato"
        verbose_name_plural = "Detalles de contrato"

    def __str__(self):
        return f"Contrato de {self.proceso}"


class HistorialEstado(models.Model):

    proceso = models.ForeignKey(Proceso, on_delete=models.CASCADE, related_name="historial")
    estado_anterior = models.ForeignKey(
        EstadoProceso, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )
    estado_nuevo = models.ForeignKey(EstadoProceso, on_delete=models.PROTECT, related_name="+")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    fecha_modificacion = models.DateField(null=True, blank=True, help_text="Fecha del memorial/actuación, si se conoce")
    observacion = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Historial de estado"
        verbose_name_plural = "Historial de estados"
        ordering = ["-creado_en"]

    def __str__(self):
        return f"{self.proceso} -> {self.estado_nuevo} ({self.creado_en:%d/%m/%Y})"


class AccionFutura(models.Model):
    proceso = models.ForeignKey(Proceso, on_delete=models.CASCADE, related_name="acciones_futuras")
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="acciones_asignadas"
    )
    descripcion = models.TextField()
    fecha_limite = models.DateField(null=True, blank=True)
    completada = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Acción futura"
        verbose_name_plural = "Acciones futuras"
        ordering = ["completada", "fecha_limite"]
        indexes = [
            models.Index(fields=["fecha_limite", "id"], condition=models.Q(completada=False),
                         name="accion_pendiente_fecha"),
        ]

    def __str__(self):
        return f"{self.descripcion[:60]} ({self.proceso})"


def ruta_almacenamiento_pdf(instance, filename):
    from django.utils import timezone
    ahora = timezone.localtime(timezone.now()) if getattr(settings, "USE_TZ", False) else timezone.now()
    uuid_str = instance.uuid if hasattr(instance, "uuid") and instance.uuid else uuid.uuid4()
    return f"pdf/{ahora.strftime('%Y/%m/%d')}/{uuid_str}.pdf"


class DocumentoProceso(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = "activo", "Activo"
        INACTIVO = "inactivo", "Inactivo"
        ELIMINADO = "eliminado", "Eliminado"

    proceso = models.ForeignKey(Proceso, on_delete=models.CASCADE, related_name="documentos")
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, db_index=True)
    nombre_documento = models.CharField(max_length=255, blank=True, verbose_name="Nombre descriptivo")
    nombre_original = models.CharField(max_length=255, blank=True, verbose_name="Nombre original")
    nombre_archivo_fisico = models.CharField(max_length=255, blank=True, verbose_name="Nombre físico")
    ruta_archivo = models.CharField(max_length=500, blank=True, verbose_name="Ruta física")
    archivo = models.FileField(upload_to=ruta_almacenamiento_pdf, max_length=500)
    extension = models.CharField(max_length=10, default="pdf")
    mime_type = models.CharField(max_length=100, default="application/pdf")
    tamanio = models.BigIntegerField(default=0, verbose_name="Tamaño en bytes")
    hash_sha256 = models.CharField(max_length=64, db_index=True, blank=True, default="", verbose_name="Hash SHA-256")
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    fecha_subida = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.ACTIVO)
    descripcion = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "Documento del proceso"
        verbose_name_plural = "Documentos del proceso"
        ordering = ["-fecha_subida"]
        constraints = [
            models.CheckConstraint(condition=models.Q(tamanio__gte=0), name="documento_tamanio_valido"),
            models.CheckConstraint(condition=models.Q(estado__in=["activo", "inactivo", "eliminado"]),
                                   name="documento_estado_valido"),
        ]

    def __str__(self):
        return self.nombre_documento or self.descripcion or self.nombre_original or str(self.uuid)

    @property
    def nombre_descarga(self):
        nombre = self.nombre_documento or self.descripcion or self.nombre_original or f"documento_{self.id}"
        if not nombre.lower().endswith(".pdf"):
            return f"{nombre}.pdf"
        return nombre

    @property
    def tamanio_humano(self):
        bytes_val = self.tamanio
        if not bytes_val and self.archivo:
            try:
                bytes_val = self.archivo.size
            except (OSError, ValueError, NotImplementedError):
                bytes_val = 0
        if not bytes_val:
            return "0 B"
        for unidad in ['B', 'KB', 'MB', 'GB']:
            if bytes_val < 1024.0:
                return f"{bytes_val:.1f} {unidad}" if unidad != 'B' else f"{bytes_val} B"
            bytes_val /= 1024.0
        return f"{bytes_val:.1f} TB"
    
class VersionDocumento(models.Model):
    """Resguardo privado de versiones retiradas. El archivo físico es inmutable."""
    proceso = models.ForeignKey(Proceso, on_delete=models.PROTECT)
    documento_id = models.BigIntegerField()
    metadatos = models.JSONField()
    archivo = models.CharField(max_length=500)
    motivo = models.CharField(max_length=20)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    fecha = models.DateTimeField(auto_now_add=True)


class Evento(models.Model):

    class Tipo(models.TextChoices):
        AUDIENCIA = "AUDIENCIA", "Audiencia"
        VENCIMIENTO = "VENCIMIENTO", "Vencimiento de plazo"
        RECORDATORIO = "RECORDATORIO", "Recordatorio"

    titulo = models.CharField(max_length=255)
    descripcion = models.TextField(blank=True)
    tipo = models.CharField(max_length=15, choices=Tipo.choices, default=Tipo.RECORDATORIO)
    fecha = models.DateField()
    hora = models.TimeField(null=True, blank=True)
    proceso = models.ForeignKey(
        Proceso, on_delete=models.CASCADE, related_name="eventos", null=True, blank=True
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Evento"
        verbose_name_plural = "Eventos"
        ordering = ["fecha", "hora"]
        indexes = [models.Index(fields=["fecha", "hora"], name="evento_fecha_hora")]

    def __str__(self):
        return f"{self.titulo} ({self.fecha})"