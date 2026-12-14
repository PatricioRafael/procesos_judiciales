import re
from django.db import connection, transaction

# Palabras que indican que el nombre corresponde a una persona jurídica
# (empresa, institución u organización), no a una persona natural.
INDICADORES_JURIDICA = [
    "S.A.", "S.R.L.", "SRL", "S.A.C.", "LTDA", "LTDA.", "& CIA", "Y CIA",
    "EMPRESA", "CONSTRUCTORA", "SOCIEDAD", "CONSORCIO", "COMPAÑIA", "COMPAÑÍA",
    "GOBIERNO", "GOBERNACION", "GOBERNACIÓN", "MINISTERIO", "ALCALDIA", "ALCALDÍA",
    "MUNICIPIO", "MUNICIPAL", "DEPARTAMENTAL", "NACIONAL", "ESTATAL", "PUBLICA", "PÚBLICA",
    "COOPERATIVA", "ASOCIACION", "ASOCIACIÓN", "FUNDACION", "FUNDACIÓN", "SINDICATO",
    "FEDERACION", "FEDERACIÓN", "COMITE", "COMITÉ", "COLEGIO",
    "UNIVERSIDAD", "INSTITUTO", "BANCO", "CAJA", "GESTORA", "SEGURO", "SEGUROS",
    "SERVICIO", "SERVICIOS", "ADMINISTRADORA", "AGENCIA", "CORPORACION", "CORPORACIÓN",
    "GADP", "G.A.D.P", "MINISTERIO PUBLICO", "MINISTERIO PÚBLICO",
]


def detectar_tipo_persona(nombre):
    from catalogos.models import Parte

    texto = (nombre or "").upper()
    for indicador in INDICADORES_JURIDICA:
        if indicador in texto:
            return Parte.TipoPersona.JURIDICA
    return Parte.TipoPersona.NATURAL


def normalizar(texto):
    return re.sub(r"\s+", " ", (texto or "")).strip()


def normalizar_mayusculas(texto):
    return normalizar(texto).upper()


def bloquear_partes(nombres):
    """Serializa búsquedas por nombre sin imponer identidad única a homónimos."""
    if connection.vendor == "postgresql":
        if not connection.in_atomic_block:
            raise RuntimeError("Se requiere una transacción para reservar las partes.")
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT pg_advisory_xact_lock(clave)
                FROM (SELECT DISTINCT hashtextextended(nombre, 73571) AS clave
                      FROM unnest(%s::text[]) AS nombres(nombre)) AS claves
                ORDER BY clave
            """, [[normalizar_mayusculas(n) for n in nombres]])


@transaction.atomic
def obtener_o_crear_parte(nombre):
    from catalogos.models import Parte

    nombre = normalizar_mayusculas(nombre)
    if not nombre:
        return None
    bloquear_partes([nombre])
    existente = Parte.objects.filter(nombre__iexact=nombre).first()
    if existente:
        return existente
    return Parte.objects.create(nombre=nombre, tipo_persona=detectar_tipo_persona(nombre))


def obtener_o_crear_juzgado(nombre):
    from catalogos.models import Juzgado

    nombre = normalizar_mayusculas(nombre) or "SIN ESPECIFICAR"
    return Juzgado.objects.get_or_create(nombre__iexact=nombre, defaults={"nombre": nombre})[0]


def obtener_o_crear_tipo_proceso(categoria, nombre):
    from catalogos.models import TipoProceso

    nombre = normalizar_mayusculas(nombre)
    if not nombre:
        return None
    return TipoProceso.objects.get_or_create(
        categoria=categoria, nombre__iexact=nombre, defaults={"nombre": nombre}
    )[0]