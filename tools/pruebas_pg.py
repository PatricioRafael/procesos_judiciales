"""Integración en un clúster temporal. No acepta URL ni credenciales externas."""
import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(binarios):
    with TemporaryDirectory(prefix="judicial-pg-") as tmp:
        directorio = Path(tmp)
        datos = directorio / "datos"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            puerto = str(sock.getsockname()[1])
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env.update(PGHOST="127.0.0.1", PGPORT=puerto, PGDATABASE="postgres", PGUSER="qa",
                   POSTGRES_DB="postgres", PGPASSWORD=secrets.token_urlsafe(),
                   APP_PASSWORD=secrets.token_urlsafe(), MIGRATION_PASSWORD=secrets.token_urlsafe(),
                   BACKUP_PASSWORD=secrets.token_urlsafe())

        def ejecutar(nombre, *args, usuario="qa", clave="PGPASSWORD"):
            programa = binarios / (nombre + ".exe" if os.name == "nt" else nombre)
            return subprocess.run(
                [programa, *args], check=True,
                # El servidor de Windows puede heredar la salida de pg_ctl.
                stdout=subprocess.PIPE if nombre == "psql" else subprocess.DEVNULL,
                env={**env, "PGUSER": usuario, "PGPASSWORD": env[clave]},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout

        clave = directorio / "pw"
        clave.write_text(env["PGPASSWORD"])
        ejecutar("initdb", "-U", "qa", "--no-locale", "-E", "UTF8", "-A", "scram-sha-256",
                 "--pwfile", clave, "-D", datos, "--no-sync")
        ejecutar("pg_ctl", "-D", datos, "-l", directorio / "pg.log", "-o",
                 f"-p {puerto} -h 127.0.0.1", "-w", "start")
        try:
            ejecutar("psql", "-X", "-q", "-f", ROOT / "deploy" / "roles.sql")
            os.environ["DJANGO_SETTINGS_MODULE"] = "gestion_procesos.test_settings"
            import django
            from gestion_procesos import test_settings
            from django.db import connections
            from django.core.management import call_command

            test_settings.DATABASES["default"] = dict(
                ENGINE="django.db.backends.postgresql", HOST="127.0.0.1", PORT=puerto,
                NAME="postgres", USER="judicial_migrador", PASSWORD=env["MIGRATION_PASSWORD"],
            )
            django.setup()
            call_command("migrate", interactive=False, verbosity=0)
            call_command("configurar_permisos")
            call_command("configurar_permisos")  # Verificar idempotencia.
            db = connections["default"]
            db.close()
            db.settings_dict.update(USER="judicial_app", PASSWORD=env["APP_PASSWORD"])
            call_command("verificar_rol")
            from django.db import DatabaseError, transaction
            from django.contrib.auth.models import User
            from django.test import Client
            from catalogos.models import Categoria, Juzgado, EstadoProceso
            from procesos.models import Proceso
            from usuarios.models import RegistroAuditoria

            usuario = User.objects.create_user("pruebas_rol")
            cliente = Client()
            cliente.force_login(usuario, backend="django.contrib.auth.backends.ModelBackend")
            if cliente.get("/procesos/dashboard/").status_code != 200:
                raise RuntimeError("El rol de ejecución no puede abrir el panel.")
            Proceso.objects.create(
                categoria=Categoria.objects.create(nombre="Civil"), nro_correlativo="1",
                estado_actual=EstadoProceso.objects.create(nombre="Inicial"),
                juzgado=Juzgado.objects.create(nombre="Primero"), abogado_responsable=usuario,
            )
            if not RegistroAuditoria.objects.filter(accion="Creado Proceso").exists():
                raise RuntimeError("No se registró el alta.")
            cliente.logout()

            def exigir_denegacion(sql):
                try:
                    with transaction.atomic():
                        with db.cursor() as cursor:
                            cursor.execute(sql)
                        raise RuntimeError("Se admitió una operación prohibida.")
                except DatabaseError as exc:
                    if getattr(exc.__cause__, "pgcode", None) not in ("42501", "25006"):
                        raise

            # Ninguna sentencia afecta filas, incluso si el permiso es incorrecto.
            for sql in (
                "UPDATE usuarios_registroauditoria SET accion = accion WHERE false",
                "DELETE FROM procesos_historialestado WHERE false",
                "DELETE FROM procesos_versiondocumento WHERE false",
                "DELETE FROM procesos_proceso WHERE false",
                "DELETE FROM django_migrations WHERE false",
            ):
                exigir_denegacion(sql)
            db.close()
            db.settings_dict.update(USER="judicial_respaldo", PASSWORD=env["BACKUP_PASSWORD"])
            with db.cursor() as cursor:
                from common.permisos_pg import verificar_identidad
                verificar_identidad(cursor, "judicial_respaldo")
            exigir_denegacion("DELETE FROM catalogos_categoria WHERE false")
            db.close()
            db.settings_dict.update(USER="judicial_app", PASSWORD=env["APP_PASSWORD"])
            print("Panel, alta, auditoría y seis denegaciones de escritura verificados.", flush=True)
            Categoria.objects.create(nombre="Prueba")
            db.close()
            copia = directorio / "prueba.dump"
            ejecutar("pg_dump", "-Fc", "--no-owner", "--no-privileges", "-f", copia,
                     usuario="judicial_respaldo", clave="BACKUP_PASSWORD")
            ejecutar("createdb", "restaurada")
            ejecutar("pg_restore", "--exit-on-error", "--no-owner", "--no-privileges",
                     "-d", "restaurada", copia)
            filas = ejecutar("psql", "-X", "-At", "-d", "restaurada", "-c",
                             "SELECT count(*) FROM catalogos_categoria WHERE nombre = 'Prueba'")
            if filas.strip() != b"1":
                raise RuntimeError("Restauración incompleta")
            print("Roles y restauración de registro sintético verificados.", flush=True)
            db.settings_dict.update(USER="qa", PASSWORD=env["PGPASSWORD"])
            call_command("test", "procesos", "usuarios", "catalogos", "core_api", "common", interactive=False)
        finally:
            ejecutar("pg_ctl", "-D", datos, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
