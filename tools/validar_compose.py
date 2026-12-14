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
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("MEDIA_DIR", "LOG_DIR", "BACKUP_DIR", "SECRETS_DIR", "TLS_CERT_DIR"):
                env[name] = str(Path(tmp) / name)
            env.update(ALLOWED_HOSTS="judicial.example.org", DB_NAME="pruebas", BACKUP_RECIPIENT="prueba")
            env.update(changes)
            empty = Path(tmp) / "empty.env"
            empty.touch()
            return subprocess.run([*CLI, "--env-file", str(empty), "-f", "docker-compose.yml",
                                   "-p", "judicial-test", "config", "--format", "json"],
                                  cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)

    def test_obligatorios(self):
        for name in ("SECRETS_DIR", "MEDIA_DIR", "LOG_DIR", "BACKUP_DIR", "TLS_CERT_DIR",
                     "ALLOWED_HOSTS", "DB_NAME", "BACKUP_RECIPIENT"):
            with self.subTest(name=name):
                result = self.config(**{name: ""})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(name, result.stderr)

    def test_aislamiento(self):
        result = self.config()
        self.assertEqual(result.returncode, 0, result.stderr)
        model = json.loads(result.stdout)
        services = model["services"]
        self.assertTrue(model["networks"]["datos"]["internal"])
        expected = {
            "web": {"django_key", "app_password", "smtp_password"},
            "db": {"admin_password", "app_password", "migration_password", "backup_password"},
            "migrate": {"django_key", "migration_password"},
            "backup": {"backup_password"}, "antivirus": set(), "proxy": set(),
        }
        self.assertEqual(set(services), set(expected))
        for name, service in services.items():
            with self.subTest(service=name):
                self.assertEqual({x["source"] for x in service.get("secrets", [])}, expected[name])
                self.assertFalse(any(k.endswith("PASSWORD") or k == "SECRET_KEY"
                                     for k in service.get("environment", {})))
                self.assertNotIn(service.get("user"), (None, "", "0", "root", "0:0"))
                self.assertIn("ALL", service["cap_drop"])
                self.assertIn("no-new-privileges:true", service["security_opt"])
                self.assertTrue(service["logging"]["options"]["max-size"])
                self.assertTrue(service["mem_limit"])
                if "image" in service:
                    self.assertRegex(service["image"], r"@sha256:[0-9a-f]{64}$")
                if name != "migrate":
                    self.assertTrue(service["healthcheck"]["test"])
                if name != "proxy":
                    self.assertFalse(service.get("ports"))
                if name not in ("db", "antivirus"):
                    self.assertTrue(service["read_only"])
        self.assertEqual(services["backup"]["healthcheck"]["test"], ["CMD", "/bin/sh", "/salud.sh"])
        self.assertEqual(services["web"]["healthcheck"]["test"], ["CMD", "python", "-m", "deploy.health"])
        self.assertTrue(next(v for v in services["backup"]["volumes"] if v["target"] == "/media")["read_only"])
        ports = services["proxy"]["ports"]
        self.assertEqual([(str(p["published"]), p["target"]) for p in ports], [("443", 8443)])
        for name, dep, condition in [
            ("migrate", "db", "service_healthy"), ("web", "antivirus", "service_healthy"),
            ("web", "migrate", "service_completed_successfully"),
            ("backup", "migrate", "service_completed_successfully"), ("proxy", "web", "service_healthy"),
        ]:
            self.assertEqual(services[name]["depends_on"][dep]["condition"], condition)

    def test_lock(self):
        lock = (ROOT / "deploy/requirements.lock").read_text().splitlines()
        for line in lock:
            self.assertRegex(line, r"^.+==[^ ]+ --hash=sha256:[0-9a-f]{64}$")
        pins = {line.split()[0].lower() for line in lock}
        for dep in (ROOT / "requirements.txt").read_text().splitlines():
            self.assertIn(dep.lower(), pins)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
