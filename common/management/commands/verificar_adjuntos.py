import hashlib
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from procesos.models import DocumentoProceso, VersionDocumento


def referencias():
    yield from DocumentoProceso.objects.values_list("archivo", "hash_sha256").iterator()
    for nombre, meta in VersionDocumento.objects.values_list("archivo", "metadatos").iterator():
        yield nombre, meta.get("hash_sha256") if isinstance(meta, dict) else None


class Command(BaseCommand):
    help = "Verifica los archivos actuales y las versiones históricas sin modificarlos."

    def handle(self, *args, **options):
        raiz = Path(settings.MEDIA_ROOT).resolve()
        errores = total = 0
        for nombre, esperado in referencias():
            total += 1
            try:
                ruta = raiz / nombre
                if (not nombre or not esperado or ruta.is_symlink() or not ruta.is_file()
                        or not ruta.resolve().is_relative_to(raiz)):
                    errores += 1
                    continue
                with ruta.open("rb") as archivo:
                    if hashlib.file_digest(archivo, "sha256").hexdigest() != esperado:
                        errores += 1
            except (OSError, ValueError):
                errores += 1
        if errores:
            raise CommandError(f"Adjuntos ausentes o sin integridad comprobada: {errores} de {total}.")
        self.stdout.write(f"Referencias verificadas: {total}.")
