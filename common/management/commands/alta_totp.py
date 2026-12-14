import base64
import sys
from getpass import getpass

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_otp.plugins.otp_totp.models import TOTPDevice

from usuarios.models import es_admin_juridico, RegistroAuditoria


class Command(BaseCommand):
    help = "Alta presencial de un autenticador TOTP en una terminal privada."

    def add_arguments(self, parser):
        parser.add_argument("usuario")

    @transaction.atomic
    def handle(self, usuario, **options):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise CommandError("Use una terminal privada interactiva sin redirección.")
        user = User.objects.select_for_update().get(username=usuario, is_active=True)
        if not (user.is_staff or es_admin_juridico(user)):
            raise CommandError("El perfil no requiere segundo factor.")
        if TOTPDevice.objects.filter(user=user, confirmed=True).exists():
            raise CommandError("Ya existe un dispositivo confirmado.")
        dispositivo = TOTPDevice.objects.create(user=user, name="Institucional", confirmed=False)
        self.stdout.write("Clave temporal de alta para el autenticador (no copiar en registros):")
        self.stdout.write(base64.b32encode(dispositivo.bin_key).decode())
        if not dispositivo.verify_token(getpass("Código de verificación: ")):
            raise CommandError("Código inválido. Alta cancelada.")
        dispositivo.confirmed = True
        dispositivo.save(update_fields=["confirmed"])
        RegistroAuditoria.objects.create(usuario_texto="Consola", accion="Alta TOTP",
                                          modulo="Acceso", detalle={"usuario_id": user.pk})
        self.stdout.write("Alta completada.")
