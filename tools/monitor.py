"""Supervisor de host sin acceso al socket Docker ni a credenciales de Django."""
import argparse
from contextlib import closing
from email.message import EmailMessage
import http.client
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import time

if __package__:
    from .continuidad import reciente, replicar
else:
    from continuidad import reciente, replicar


def https(host):
    contexto = ssl.create_default_context()
    with closing(http.client.HTTPSConnection(host, timeout=10, context=contexto)) as cliente:
        cliente.connect()
        vence = ssl.cert_time_to_seconds(cliente.sock.getpeercert()["notAfter"])
        if vence - time.time() < 14 * 86400:
            return "tls_proximo_a_vencer"
        cliente.request("GET", "/login/")
        respuesta = cliente.getresponse()
        if respuesta.status != 200 or not respuesta.getheader("Strict-Transport-Security"):
            return "login_o_hsts"
    return None


def revisar(host, local, externo, medios):
    fallos = []
    try:
        estado = https(host)
        if estado:
            fallos.append(estado)
    except (OSError, ValueError, http.client.HTTPException, KeyError):
        fallos.append("https")
    for nombre, ruta in [("local", local), ("replica", externo), ("media", medios)]:
        try:
            if nombre == "replica" and not ruta.is_mount():
                fallos.append("sin_montaje")
                continue
            disco = shutil.disk_usage(ruta)
            if disco.free < disco.total * 0.15:
                fallos.append("espacio_" + nombre)
            if nombre != "media":
                copia = reciente(ruta)
                for archivo in ("SHA256SUMS", "db.dump.age", "media.tar.age"):
                    fichero = copia / archivo
                    if fichero.is_symlink() or not fichero.is_file() or not fichero.stat().st_size:
                        raise ValueError
        except (OSError, ValueError):
            fallos.append("revisar_" + nombre)
    return fallos


def avisar(destino, fallos):
    correo = EmailMessage()
    correo["To"] = destino
    correo["Subject"] = "Alerta de continuidad judicial"
    correo.set_content("Controles con fallo: " + ", ".join(fallos))
    subprocess.run(["/usr/sbin/sendmail", "-oi", "-t"], input=correo.as_bytes(),
                   timeout=20, check=True, stderr=subprocess.DEVNULL)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("modo", choices=("vigilar", "replicar"))
    p.add_argument("--host", required=True)
    p.add_argument("--local", required=True, type=Path)
    p.add_argument("--externo", required=True, type=Path)
    p.add_argument("--media", required=True, type=Path)
    p.add_argument("--avisar")
    args = p.parse_args()
    if args.modo == "vigilar":
        fallos = revisar(args.host, args.local, args.externo, args.media)
    else:
        fallos = []
        try:
            if not args.externo.is_mount():
                raise ValueError
            replicar(reciente(args.local), args.externo)
        except (OSError, ValueError):
            fallos.append("replica_o_integridad")
    if fallos and args.avisar:
        try:
            avisar(args.avisar, fallos)
        except (OSError, ValueError, subprocess.SubprocessError):
            fallos.append("notificacion")
    print(json.dumps({"control": args.modo, "fallos": fallos}), flush=True)
    return int(bool(fallos))


if __name__ == "__main__":
    sys.exit(main())
