#!/bin/sh
set -eu -o pipefail
umask 077
while true; do
    dir="/backups/$(date -u +%Y%m%dT%H%M%SZ)"
    mkdir "$dir"
    cd "$dir"
    PGPASSWORD="$(cat /run/secrets/backup_password)" pg_dump -Fc --no-owner --no-privileges | age -r "$BACKUP_RECIPIENT" -o db.dump.age
    tar -C /media -cf - . | age -r "$BACKUP_RECIPIENT" -o media.tar.age
    sha256sum db.dump.age media.tar.age > SHA256SUMS
    sha256sum -c SHA256SUMS
    touch copia.ok
    sleep 86400
done
