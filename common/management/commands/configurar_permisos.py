from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from common.permisos_pg import GRUPOS, MATRIZ, tabla_anterior, verificar_identidad, verificar_tablas


class Command(BaseCommand):
    help = "Aplica la matriz de permisos tras migrar una base PostgreSQL dedicada."

    @transaction.atomic
    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            raise CommandError("Se requiere PostgreSQL.")
        with connection.cursor() as cursor:
            verificar_identidad(cursor, "judicial_migrador")
            # Retirar concesiones automáticas de la fase 1 en objetos del migrador.
            for tipo in ("TABLES", "SEQUENCES"):
                cursor.execute(
                    f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON {tipo} "
                    "FROM judicial_app, judicial_respaldo"
                )
                cursor.execute(
                    f"REVOKE ALL ON ALL {tipo} IN SCHEMA public FROM judicial_app, judicial_respaldo"
                )

            for permisos, tablas in GRUPOS.items():
                objetos = ", ".join("public." + connection.ops.quote_name(t) for t in tablas)
                cursor.execute(f"GRANT {', '.join(permisos)} ON {objetos} TO judicial_app")
                cursor.execute(f"GRANT SELECT ON {objetos} TO judicial_respaldo")

            if tabla_anterior(cursor):
                cursor.execute("GRANT SELECT ON public.otp_totp_totpdevice TO judicial_respaldo")
            cursor.execute("""
                SELECT seq.relname, t.relname
                FROM pg_class seq
                JOIN pg_depend d ON d.objid = seq.oid AND d.classid = 'pg_class'::regclass
                JOIN pg_class t ON t.oid = d.refobjid AND d.refclassid = 'pg_class'::regclass
                WHERE seq.relkind = 'S' AND d.deptype IN ('i','a')
                  AND seq.relnamespace = 'public'::regnamespace
            """)
            for nombre, tabla in cursor.fetchall():
                if tabla in MATRIZ or tabla == "otp_totp_totpdevice":
                    objeto = "public." + connection.ops.quote_name(nombre)
                    cursor.execute(f"GRANT SELECT ON SEQUENCE {objeto} TO judicial_respaldo")
                    if "INSERT" in MATRIZ.get(tabla, ()):
                        cursor.execute(f"GRANT USAGE ON SEQUENCE {objeto} TO judicial_app")
            for rol in ("judicial_app", "judicial_respaldo"):
                verificar_tablas(cursor, rol)
