from django.contrib.auth.models import User
from rest_framework import serializers
from catalogos.utils import normalizar_mayusculas
from usuarios.models import es_admin_juridico
from procesos.acceso import procesos_visibles

from catalogos.models import Categoria, EstadoProceso, Juzgado, Parte, TipoProceso
from procesos.models import (
    AccionFutura,
    DetalleContrato,
    DocumentoProceso,
    HistorialEstado,
    Proceso,
    ProcesoParte,
)


class UsuarioResumenSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name"]


class CategoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Categoria
        fields = ["id", "nombre", "orden"]


class NombreCatalogoMixin:
    def validate(self, attrs):
        attrs = super().validate(attrs)
        nombre = attrs.get("nombre", getattr(self.instance, "nombre", ""))
        if "nombre" in attrs:
            nombre = attrs["nombre"] = normalizar_mayusculas(nombre)
            if len(nombre) > 255:
                raise serializers.ValidationError({"nombre": "El nombre normalizado excede 255 caracteres."})
        qs = self.Meta.model.objects.filter(nombre__iexact=nombre)
        if self.Meta.model is TipoProceso:
            categoria = attrs.get("categoria", getattr(self.instance, "categoria", None))
            qs = qs.filter(categoria=categoria)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({"nombre": "El nombre ya existe en este catálogo."})
        return attrs


class TipoProcesoSerializer(NombreCatalogoMixin, serializers.ModelSerializer):
    class Meta:
        model = TipoProceso
        fields = ["id", "nombre", "categoria"]


class JuzgadoSerializer(NombreCatalogoMixin, serializers.ModelSerializer):
    class Meta:
        model = Juzgado
        fields = ["id", "nombre", "tipo"]


class EstadoProcesoSerializer(serializers.ModelSerializer):
    class Meta:
        model = EstadoProceso
        fields = ["id", "nombre", "orden", "es_final"]


class ParteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Parte
        fields = ["id", "nombre", "tipo_persona"]


class ProcesoParteSerializer(serializers.ModelSerializer):
    parte_nombre = serializers.CharField(source="parte.nombre", read_only=True)

    class Meta:
        model = ProcesoParte
        fields = ["id", "parte", "parte_nombre", "rol"]


class DetalleContratoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DetalleContrato
        fields = ["proyecto", "nro_contrato", "fecha_contrato", "motivo_demanda"]


class SubrecursoSerializer(serializers.ModelSerializer):
    def get_fields(self):
        fields = super().get_fields()
        if "request" in self.context:
            fields["proceso"].queryset = procesos_visibles(self.context["request"].user)
        return fields


class HistorialEstadoSerializer(SubrecursoSerializer):
    usuario = UsuarioResumenSerializer(read_only=True)
    estado_nuevo_nombre = serializers.CharField(source="estado_nuevo.nombre", read_only=True)

    class Meta:
        model = HistorialEstado
        fields = [
            "id", "proceso", "estado_anterior", "estado_nuevo", "estado_nuevo_nombre",
            "usuario", "fecha_modificacion", "observacion", "creado_en",
        ]
        read_only_fields = ["usuario", "creado_en"]


class AccionFuturaSerializer(SubrecursoSerializer):
    def validate_responsable_id(self, value):
        user = self.context["request"].user
        if not es_admin_juridico(user) and value != user:
            raise serializers.ValidationError("Responsable no autorizado.")
        return value

    responsable = UsuarioResumenSerializer(read_only=True)
    responsable_id = serializers.PrimaryKeyRelatedField(
        source="responsable", queryset=User.objects.filter(is_active=True, perfil__activo=True), write_only=True, required=False
    )

    class Meta:
        model = AccionFutura
        fields = ["id", "proceso", "descripcion", "fecha_limite", "completada", "responsable", "responsable_id", "creado_en"]


class DocumentoProcesoSerializer(serializers.ModelSerializer):
    nombre = serializers.CharField(source="nombre_documento", read_only=True)
    tipo = serializers.CharField(source="mime_type", read_only=True)
    usuario_id = serializers.IntegerField(source="subido_por_id", read_only=True)

    class Meta:
        model = DocumentoProceso
        fields = [
            "id", "uuid", "proceso", "nombre", "nombre_documento", "nombre_original",
            "extension", "mime_type", "tipo", "tamanio", "hash_sha256", "usuario_id", "subido_por", "fecha_subida",
            "fecha_actualizacion", "estado",
        ]
        read_only_fields = fields


class ProcesoListaSerializer(serializers.ModelSerializer):

    categoria_nombre = serializers.CharField(source="categoria.nombre", read_only=True)
    juzgado_nombre = serializers.CharField(source="juzgado.nombre", read_only=True)
    estado_nombre = serializers.CharField(source="estado_actual.nombre", read_only=True)
    abogado_nombre = serializers.SerializerMethodField()

    class Meta:
        model = Proceso
        fields = [
            "id", "nro_correlativo", "nurej", "categoria", "categoria_nombre",
            "juzgado_nombre", "estado_nombre", "abogado_nombre",
            "activo", "actualizado_en",
        ]

    def get_abogado_nombre(self, obj):
        if not obj.abogado_responsable:
            return None
        return obj.abogado_responsable.get_full_name() or obj.abogado_responsable.username


class ProcesoDetalleSerializer(serializers.ModelSerializer):

    partes = ProcesoParteSerializer(many=True, read_only=True)
    historial = HistorialEstadoSerializer(many=True, read_only=True)
    acciones_futuras = AccionFuturaSerializer(many=True, read_only=True)
    documentos = DocumentoProcesoSerializer(many=True, read_only=True)
    detalle_contrato = DetalleContratoSerializer(required=False)
    abogado_responsable = UsuarioResumenSerializer(read_only=True)
    abogado_responsable_id = serializers.PrimaryKeyRelatedField(
        source="abogado_responsable", queryset=User.objects.filter(is_active=True, perfil__activo=True), write_only=True, required=False
    )

    class Meta:
        model = Proceso
        fields = [
            "id", "nro_correlativo", "nurej", "categoria", "tipo_proceso", "juzgado",
            "estado_actual", "abogado_responsable", "abogado_responsable_id",
            "fecha_registro", "activo", "creado_en", "actualizado_en",
            "partes", "historial", "acciones_futuras", "documentos", "detalle_contrato",
        ]
        read_only_fields = ["creado_en", "actualizado_en", "nro_correlativo"]

    def validate(self, attrs):
        user = self.context["request"].user
        if not es_admin_juridico(user) and attrs.get("abogado_responsable", user) != user:
            raise serializers.ValidationError("Reasignación no autorizada.")
        categoria = attrs.get("categoria", getattr(self.instance, "categoria", None))
        tipo = attrs.get("tipo_proceso", getattr(self.instance, "tipo_proceso", None))
        if self.instance and categoria != self.instance.categoria:
            raise serializers.ValidationError("El traslado de categoría requiere revisión del correlativo.")
        if tipo and tipo.categoria_id != categoria.pk:
            raise serializers.ValidationError("El tipo no pertenece a la categoría.")
        return attrs

    def update(self, instance, validated_data):
        detalle_data = validated_data.pop("detalle_contrato", None)
        instance = super().update(instance, validated_data)
        if detalle_data is not None:
            DetalleContrato.objects.update_or_create(proceso=instance, defaults=detalle_data)
        return instance

    def create(self, validated_data):
        detalle_data = validated_data.pop("detalle_contrato", None)
        proceso = super().create(validated_data)
        if detalle_data:
            DetalleContrato.objects.create(proceso=proceso, **detalle_data)
        return proceso