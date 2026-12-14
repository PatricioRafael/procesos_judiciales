from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Rechaza el arranque web con un rol administrativo."

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                       OR has_schema_privilege(current_user, 'public', 'CREATE')
                       OR current_user <> 'judicial_app'
                FROM pg_roles WHERE rolname = current_user
            """)
            if cursor.fetchone() != (False,):
                raise CommandError("Rol de ejecución inadecuado.")
