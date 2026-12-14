#!/bin/sh
# El entrypoint oficial también puede cargar este archivo con source.
(
    set -eu
    APP_PASSWORD="$(cat /run/secrets/app_password)"
    MIGRATION_PASSWORD="$(cat /run/secrets/migration_password)"
    BACKUP_PASSWORD="$(cat /run/secrets/backup_password)"
    test -n "$APP_PASSWORD" && test -n "$MIGRATION_PASSWORD" && test -n "$BACKUP_PASSWORD" || exit 1
    export APP_PASSWORD MIGRATION_PASSWORD BACKUP_PASSWORD
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f /roles.sql
)
