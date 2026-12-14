"""Verificación, réplica y preparación de recuperación sin conexión a bases reales."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

CIFRADOS = ("db.dump.age", "media.tar.age")
ARCHIVOS = (*CIFRADOS, "SHA256SUMS", "copia.ok")


def exigir(condicion, codigo):
    if not condicion:
        raise ValueError(codigo)


def regular(ruta):
    return not ruta.is_symlink() and ruta.is_file()


def comprobar(copia):
    exigir(copia.is_dir() and not copia.is_symlink(), "directorio_invalido")
    exigir(all(regular(copia / n) for n in ARCHIVOS), "incompleta")
    manifiesto = copia / "SHA256SUMS"
    exigir(manifiesto.stat().st_size < 512, "manifiesto_invalido")
    lineas = manifiesto.read_bytes().splitlines()
    exigir(len(lineas) == 2, "manifiesto_invalido")
    for nombre, linea in zip(CIFRADOS, lineas, strict=True):
        ruta = copia / nombre
        exigir(ruta.stat().st_size > 0, "vacio")
        with ruta.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        exigir(linea == f"{digest}  {nombre}".encode(), "integridad")
    return manifiesto.read_bytes()


def reciente(base, ahora=None):
    ahora = time.time() if ahora is None else ahora
    candidatos = [p for p in base.iterdir() if re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", p.name)]
    exigir(candidatos, "sin_copia")
    copia = max(candidatos, key=lambda p: p.name)
    inicio = datetime.strptime(copia.name, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    exigir(0 <= ahora - inicio.timestamp() < 90000, "copia_vencida")
    exigir(regular(copia / "copia.ok"), "sin_marca")
    exigir(0 <= ahora - (copia / "copia.ok").stat().st_mtime < 90000, "marca_invalida")
    return copia


def replicar(copia, destino):
    esperado = comprobar(copia)
    exigir(destino.is_dir() and not destino.is_symlink(), "destino_invalido")
    exigir(not destino.resolve().is_relative_to(copia.parent.resolve()), "destino_local")
    final = destino / copia.name
    if final.exists():
        exigir(comprobar(final) == esperado, "replica_distinta")
        return
    with tempfile.TemporaryDirectory(dir=destino, prefix=".replica-") as tmp:
        salida = Path(tmp) / "datos"
        salida.mkdir(mode=0o700)
        for nombre in ARCHIVOS:
            shutil.copy2(copia / nombre, salida / nombre, follow_symlinks=False)
        exigir(comprobar(salida) == esperado, "replica_distinta")
        salida.rename(final)


def extraer(tar, destino):
    destino.mkdir(mode=0o700)
    with tarfile.open(tar, mode="r:") as contenedor:
        for entrada in contenedor:
            exigir(entrada.isdir() or entrada.isreg(), "tipo_no_permitido")
            exigir(not entrada.name.startswith("/") and not any(c in entrada.name for c in "\\:"),
                   "ruta_invalida")
            ruta = destino / entrada.name
            exigir(".." not in entrada.name.split("/") and ruta.resolve().is_relative_to(destino.resolve()),
                   "ruta_invalida")
            if entrada.isdir():
                ruta.mkdir(mode=0o700, parents=True, exist_ok=True)
            else:
                ruta.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with contenedor.extractfile(entrada) as origen, ruta.open("xb") as salida:
                    shutil.copyfileobj(origen, salida)


def preparar(copia, clave, destino, age="age", pg_restore="pg_restore"):
    exigir(not destino.exists() and not destino.is_symlink(), "destino_ocupado")
    exigir(not destino.resolve().is_relative_to(copia.resolve()), "destino_invalido")
    comprobar(copia)
    with tempfile.TemporaryDirectory(dir=destino.parent, prefix=".recuperacion-") as tmp:
        salida = Path(tmp) / "restauracion"
        salida.mkdir(mode=0o700)
        for archivo, ruta in zip(CIFRADOS, (salida / "db.dump", Path(tmp) / "media.tar"), strict=True):
            subprocess.run([age, "-d", "-i", clave, "-o", ruta, copia / archivo],
                           check=True, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([pg_restore, "--list", salida / "db.dump"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        extraer(Path(tmp) / "media.tar", salida / "media")
        salida.rename(destino)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="accion", required=True)
    for accion in ("verificar", "replicar", "preparar"):
        p = sub.add_parser(accion)
        p.add_argument("origen", type=Path)
        if accion != "verificar":
            p.add_argument("destino", type=Path)
        if accion == "preparar":
            p.add_argument("--identidad", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.accion == "verificar":
            comprobar(reciente(args.origen))
        elif args.accion == "replicar":
            exigir(args.destino.is_mount(), "replica_sin_montaje")
            replicar(reciente(args.origen), args.destino)
        else:
            preparar(args.origen, args.identidad, args.destino)
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as exc:
        codigo = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z_]+", str(exc)) else "fallo"
        print(json.dumps({"accion": args.accion, "estado": codigo}), file=sys.stderr)
        return 1
    print(json.dumps({"accion": args.accion, "estado": "ok"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
