from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django_otp.plugins.otp_totp.models import TOTPDevice

from usuarios.models import RegistroAuditoria


class AltaTotpTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("operador")

    def ejecutar(self, user, interactivo=True, valido=True):
        modulo = "common.management.commands.alta_totp"
        with (
            patch(modulo + ".sys") as consola,
            patch(modulo + ".getpass", return_value="000000"),
            patch.object(TOTPDevice, "verify_token", return_value=valido),
        ):
            consola.stdin.isatty.return_value = interactivo
            consola.stdout.isatty.return_value = interactivo
            call_command("alta_totp", user.username, stdout=StringIO())

    def test_alta_y_rechazo_de_segundo_dispositivo(self):
        self.ejecutar(self.user)
        with self.assertRaises(CommandError):
            self.ejecutar(self.user)
        self.assertTrue(TOTPDevice.objects.get(user=self.user).confirmed)
        self.assertEqual(RegistroAuditoria.objects.filter(accion="Alta TOTP").count(), 1)

    def test_codigo_invalido_revierte_alta(self):
        with self.assertRaises(CommandError):
            self.ejecutar(self.user, valido=False)
        self.assertFalse(TOTPDevice.objects.exists())
        self.assertFalse(RegistroAuditoria.objects.filter(accion="Alta TOTP").exists())

    def test_requiere_terminal_y_rol(self):
        with self.assertRaises(CommandError):
            self.ejecutar(self.user, interactivo=False)
        with self.assertRaises(CommandError):
            self.ejecutar(User.objects.create_user("abogado"))
        self.assertFalse(TOTPDevice.objects.exists())
