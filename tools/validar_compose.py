"""Valida el modelo efectivo sin daemon, archivos reales ni arranque."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = sys.argv[1:] or ["docker", "compose"]


class ComposeTest(unittest.TestCase):
    def config(self, **changes):
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "SYSTEMROOT", "HOME", "USERPROFILE", "TEMP", "TMP"}}
        env.update(changes)
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty.env"
            empty.touch()
            return subprocess.run([*CLI, "--env-file", str(empty), "-f", "docker-compose.yml",
                                   "config", "--format", "json"], cwd=ROOT, env=env,
                                  capture_output=True, text=True, timeout=30)

    def test_aislamiento(self):
        result = self.config()
        self.assertEqual(result.returncode, 0, result.stderr)
        servicios = json.loads(result.stdout)["services"]
        for servicio in servicios.values():
            self.assertFalse(servicio.get("privileged"))
            self.assertIn("ALL", servicio["cap_drop"])
            self.assertIn("no-new-privileges:true", servicio["security_opt"])
            self.assertTrue(servicio["healthcheck"]["test"])
            self.assertNotIn(servicio["user"], ("root", "0", "0:0"))
            self.assertFalse({"SECRET_KEY", "POSTGRES_PASSWORD", "DB_PASSWORD"} & servicio["environment"].keys())
        self.assertTrue(servicios["web"]["read_only"])
        self.assertEqual(servicios["db"]["build"]["target"], "db")

    def test_persistencia(self):
        result = self.config()
        self.assertEqual(result.returncode, 0, result.stderr)
        servicios = json.loads(result.stdout)["services"]
        montajes = {k: {v["target"]: v for v in s["volumes"]} for k, s in servicios.items()}
        self.assertEqual(montajes["db"]["/var/lib/postgresql/data"]["source"], "postgres_data")
        self.assertEqual(montajes["web"]["/app/media"]["source"], "media")
        for nombre in ("web", "db"):
            clave = montajes[nombre]["/run/judicial"]
            self.assertEqual(clave["source"], "claves")
            self.assertEqual(clave.get("read_only", False), nombre == "web")

    def test_http_local(self):
        result = self.config()
        self.assertEqual(result.returncode, 0, result.stderr)
        modelo = json.loads(result.stdout)
        self.assertTrue(modelo["networks"]["datos"]["internal"])
        servicios = modelo["services"]
        self.assertEqual(set(servicios), {"db", "web"})
        self.assertFalse(servicios["db"].get("ports"))
        self.assertEqual(set(servicios["db"]["networks"]), {"datos"})
        web = servicios["web"]
        self.assertEqual(web["environment"]["DJANGO_SETTINGS_MODULE"], "gestion_procesos.settings")
        self.assertEqual(web["environment"]["DB_USER"], "judicial_app")
        self.assertEqual(web["environment"]["DB_PASSWORD_FILE"], "/run/judicial/app_password")
        self.assertEqual(web["depends_on"]["db"]["condition"], "service_healthy")
        self.assertEqual([(p["host_ip"], p["target"]) for p in web["ports"]], [("127.0.0.1", 8000)])
        self.assertTrue(1 <= int(web["ports"][0]["published"]) <= 65535)
        self.assertEqual(set(modelo["volumes"]), {"postgres_data", "media", "claves"})
        self.assertEqual(servicios["db"]["environment"]["POSTGRES_DB"], web["environment"]["DB_NAME"])

    def test_ajustes_http(self):
        resultado = self.config(HTTP_PORT="8081",
                                HTTP_TIME_ZONE="UTC", HTTP_IDLE_SECONDS="900")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        web = json.loads(resultado.stdout)["services"]["web"]
        self.assertEqual(str(web["ports"][0]["published"]), "8081")
        self.assertEqual(web["environment"]["HTTP_TIME_ZONE"], "UTC")
        self.assertEqual(web["environment"]["HTTP_IDLE_SECONDS"], "900")

    def test_lock(self):
        lock = (ROOT / "deploy/requirements.lock").read_text().splitlines()
        for line in lock:
            self.assertRegex(line, r"^.+==[^ ]+ --hash=sha256:[0-9a-f]{64}$")
        pins = {line.split()[0].lower() for line in lock}
        for dep in (ROOT / "requirements.txt").read_text().splitlines():
            self.assertIn(dep.lower(), pins)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
