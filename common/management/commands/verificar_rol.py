from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from common.permisos_pg import verificar_identidad, verificar_tablas


class Command(BaseCommand):
    help = "Rechaza una identidad de ejecución o permisos incompatibles."

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            raise CommandError("Se requiere PostgreSQL.")
        with connection.cursor() as cursor:
            verificar_identidad(cursor, "judicial_app")
            verificar_tablas(cursor, "judicial_app")
