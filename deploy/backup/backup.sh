#!/bin/sh
set -eu -o pipefail
umask 077

# Publicar únicamente después de validar las dos salidas cifradas.
trap 'echo "backup_interrumpido" >&2' EXIT
export PGCONNECT_TIMEOUT=10
while true; do
    inicio=$(date +%s)
    marca=$(date -u +%Y%m%dT%H%M%SZ)
    final="/backups/$marca"
    test ! -e "$final"
    parcial=$(mktemp -d "/backups/.pendiente-$marca.XXXXXX")
    (
        cd "$parcial"
        PGPASSWORD="$(cat /run/secrets/backup_password)" pg_dump -Fc --no-owner --no-privileges --lock-wait-timeout=60s | age -r "$BACKUP_RECIPIENT" -o db.dump.age
        tar -C /media -cf - . | age -r "$BACKUP_RECIPIENT" -o media.tar.age
        test -s db.dump.age && test -s media.tar.age || exit 1
        sha256sum db.dump.age media.tar.age > SHA256SUMS
        sha256sum -c SHA256SUMS
        touch copia.ok
    )
    mv -T "$parcial" "$final"
    echo "backup_completo $marca"
    espera=$((86400 - $(date +%s) + inicio))
    if [ "$espera" -lt 60 ]; then espera=60; fi
    sleep "$espera"
done
