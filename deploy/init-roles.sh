#!/bin/sh
set -eu
umask 077
# Este script solo se ejecuta si el volumen PostgreSQL está vacío.
for archivo in app_password migration_password django_key; do
    if [ ! -s "/run/judicial/$archivo" ]; then
        head -c 48 /dev/urandom | base64 > "/run/judicial/$archivo"
        chmod 0444 "/run/judicial/$archivo"
    fi
done
APP_PASSWORD="$(cat /run/judicial/app_password)"
MIGRATION_PASSWORD="$(cat /run/judicial/migration_password)"
BACKUP_PASSWORD="$(head -c 48 /dev/urandom | base64)"
export APP_PASSWORD MIGRATION_PASSWORD BACKUP_PASSWORD
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f /roles.sql
