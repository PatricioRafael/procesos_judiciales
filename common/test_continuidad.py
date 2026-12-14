from datetime import datetime, timezone
import hashlib
from io import BytesIO
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from tools.continuidad import comprobar, extraer, preparar, reciente, replicar


class ContinuidadTest(SimpleTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.base = self.raiz / "local"
        self.replica = self.raiz / "externa"
        self.replica.mkdir()
        self.copia = self.base / "20261214T000000Z"
        self.copia.mkdir(parents=True)
        self.ahora = datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp()
        lineas = []
        for nombre in ("db.dump.age", "media.tar.age"):
            datos = nombre.encode()
            (self.copia / nombre).write_bytes(datos)
            lineas.append(hashlib.sha256(datos).hexdigest() + "  " + nombre)
        (self.copia / "SHA256SUMS").write_text("\n".join(lineas))
        marca = self.copia / "copia.ok"
        marca.touch()
        os.utime(marca, (self.ahora, self.ahora))

    def test_ignora_parcial_y_marca_arbitraria(self):
        (self.base / ".pendiente-ensayo").mkdir()
        (self.base / "otra.ok").touch()
        self.assertEqual(reciente(self.base, self.ahora), self.copia)
        for instante in (self.ahora - 1, self.ahora + 90000):
            with self.assertRaises(ValueError):
                reciente(self.base, instante)

    def test_no_oculta_ultima_incompleta(self):
        (self.base / "20261214T010000Z").mkdir()
        with self.assertRaises(ValueError):
            reciente(self.base, self.ahora + 3600)

    def test_integridad_y_manifiesto_cerrado(self):
        ruta = self.copia / "SHA256SUMS"
        correcto = comprobar(self.copia)
        ruta.write_bytes(correcto + b"otra entrada")
        with self.assertRaises(ValueError):
            comprobar(self.copia)
        ruta.write_bytes(correcto)
        (self.copia / "media.tar.age").write_bytes(b"alterado")
        with self.assertRaises(ValueError):
            comprobar(self.copia)

    def test_replica_idempotente_no_sobrescribe(self):
        for _ in range(2):
            replicar(self.copia, self.replica)
        archivo = self.replica / self.copia.name / "db.dump.age"
        archivo.write_bytes(b"distinto")
        with self.assertRaises(ValueError):
            replicar(self.copia, self.replica)
        self.assertEqual(archivo.read_bytes(), b"distinto")

    def test_rechaza_destino_ocupado(self):
        with self.assertRaises(ValueError):
            preparar(self.copia, self.raiz / "test.key", self.replica)
        with self.assertRaises(ValueError):
            replicar(self.copia, self.base)

    def test_tar_sin_enlaces_ni_rutas_externas(self):
        ruta = self.raiz / "ejemplo.tar"
        for i, nombre in enumerate(["../fuera", "/absoluta", "C:/fuera", "enlace"]):
            with tarfile.open(ruta, "w") as contenedor:
                entrada = tarfile.TarInfo(nombre)
                if nombre == "enlace":
                    entrada.type = tarfile.SYMTYPE
                    entrada.linkname = "../fuera"
                contenedor.addfile(entrada)
            with self.assertRaises(ValueError):
                extraer(ruta, self.raiz / str(i))
        self.assertFalse((self.raiz / "fuera").exists())

    def test_tar_y_verificacion_documental(self):
        ruta = self.raiz / "ejemplo.tar"
        with tarfile.open(ruta, "w") as contenedor:
            entrada = tarfile.TarInfo("./pdf/documento.pdf")
            entrada.size = 3
            contenedor.addfile(entrada, BytesIO(b"pdf"))
        destino = self.raiz / "media"
        extraer(ruta, destino)
        with self.settings(MEDIA_ROOT=destino), patch(
            "common.management.commands.verificar_adjuntos.referencias"
        ) as refs:
            refs.return_value = [("pdf/documento.pdf", hashlib.sha256(b"pdf").hexdigest())]
            call_command("verificar_adjuntos", verbosity=0)
            for caso in [("pdf/documento.pdf", "alterado"), ("ausente", "hash"), ("../ejemplo.tar", "hash")]:
                refs.return_value = [caso]
                with self.assertRaises(CommandError):
                    call_command("verificar_adjuntos")

    def test_vigilancia_sin_montaje_y_con_poco_espacio(self):
        from types import SimpleNamespace
        from tools.monitor import revisar

        with patch("tools.monitor.https", side_effect=TimeoutError), patch(
            "tools.monitor.shutil.disk_usage", return_value=SimpleNamespace(free=10, total=100)
        ), patch("tools.monitor.reciente", return_value=self.copia):
            fallos = revisar("example.invalid", self.base, self.replica, self.raiz)
        self.assertEqual(fallos, ["https", "espacio_local", "sin_montaje", "espacio_media"])

    def test_alarma_no_incluye_datos_del_expediente(self):
        from tools.monitor import avisar

        with patch("tools.monitor.subprocess.run") as enviar:
            avisar("admin@example.invalid", ["espacio_media"])
        cuerpo = enviar.call_args.kwargs["input"]
        self.assertIn(b"espacio_media", cuerpo)
        self.assertNotIn(str(self.raiz).encode(), cuerpo)

    def test_https_vencimiento_y_hsts(self):
        from tools.monitor import https

        with patch("tools.monitor.http.client.HTTPSConnection") as conectar, patch(
            "tools.monitor.ssl.cert_time_to_seconds", return_value=self.ahora
        ) as expira, patch("tools.monitor.time.time", return_value=self.ahora):
            self.assertEqual(https("example.invalid"), "tls_proximo_a_vencer")
            expira.return_value += 30 * 86400
            respuesta = conectar.return_value.getresponse.return_value
            respuesta.status = 200
            respuesta.getheader.return_value = None
            self.assertEqual(https("example.invalid"), "login_o_hsts")
            respuesta.getheader.return_value = "max-age=31536000"
            self.assertIsNone(https("example.invalid"))
