"""Contrato de privilegios para una base exclusiva del sistema judicial."""
from django.core.management.base import CommandError

LECTURA = ("SELECT",)
ANEXAR = (*LECTURA, "INSERT")
EDITAR = (*ANEXAR, "UPDATE")
GESTIONAR = (*EDITAR, "DELETE")

GRUPOS = {
    LECTURA: ("django_migrations", "django_content_type", "auth_permission"),
    ANEXAR: ("django_admin_log", "usuarios_registroauditoria", "procesos_historialestado",
             "procesos_versiondocumento"),
    EDITAR: ("procesos_proceso", "auth_user", "usuarios_perfil", "usuarios_estadoacceso"),
    GESTIONAR: (
        "auth_group", "auth_group_permissions", "auth_user_groups", "auth_user_user_permissions",
        "django_session", "axes_accessfailurelog", "axes_accessattempt", "axes_accessattemptexpiration",
        "axes_accesslog", "catalogos_categoria", "catalogos_tipoproceso",
        "catalogos_juzgado", "catalogos_estadoproceso", "catalogos_parte", "procesos_procesoparte",
        "procesos_detallecontrato", "procesos_accionfutura", "procesos_documentoproceso", "procesos_evento",
    ),
}
MATRIZ = {tabla: permisos for permisos, tablas in GRUPOS.items() for tabla in tablas}


def verificar_identidad(cursor, rol):
    cursor.execute("""
        SELECT current_user = %s AND session_user = current_user
          AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
          AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
          AND NOT has_database_privilege(current_database(), 'CREATE')
          AND NOT EXISTS (SELECT FROM pg_database WHERE datname = current_database() AND datdba = r.oid)
          AND has_schema_privilege('public', 'CREATE') = %s
          AND current_schema() = 'public'
        FROM pg_roles r WHERE rolname = current_user
    """, [rol, rol == "judicial_migrador"])
    if cursor.fetchone() != (True,):
        raise CommandError(f"Identidad o privilegios incompatibles con el rol {rol}.")


def tabla_anterior(cursor):
    # Conservar copias de instalaciones anteriores sin conceder acceso al usuario web.
    cursor.execute("SELECT to_regclass('public.otp_totp_totpdevice') IS NOT NULL")
    return cursor.fetchone()[0]


def verificar_tablas(cursor, rol):
    # Los permisos efectivos también incluyen concesiones a PUBLIC y por columnas.
    cursor.execute("""
        SELECT c.relname, p.priv
        FROM pg_class c CROSS JOIN unnest(ARRAY[
            'SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'
        ]) AS p(priv)
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r','p','v','m','f')
          AND (has_table_privilege(%s, c.oid, p.priv)
               OR CASE WHEN p.priv IN ('SELECT','INSERT','UPDATE','REFERENCES')
                  THEN has_any_column_privilege(%s, c.oid, p.priv) ELSE false END)
    """, [rol, rol])
    reales = set(cursor.fetchall())
    esperados = {(tabla, permiso) for tabla, permisos in MATRIZ.items()
                 for permiso in (LECTURA if rol == "judicial_respaldo" else permisos)}
    if rol == "judicial_respaldo" and tabla_anterior(cursor):
        esperados.add(("otp_totp_totpdevice", "SELECT"))
    if reales != esperados:
        diferencias = sorted({t for t, _ in reales ^ esperados})
        raise CommandError(f"Permisos incorrectos para {rol} en {', '.join(diferencias)}.")
