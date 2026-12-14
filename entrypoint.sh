#!/bin/sh
set -eu
umask 027
if [ "$1" = gunicorn ]; then
    (
        export DB_USER=judicial_migrador DB_PASSWORD_FILE=/run/judicial/migration_password
        if [ "${JUDICIAL_BASE_EXISTENTE:-0}" = 1 ]; then
            python manage.py migrate --check
        else
            python manage.py migrate --noinput
        fi
        python manage.py configurar_permisos
    )
    python manage.py verificar_rol
    python manage.py collectstatic --noinput
fi
exec "$@"
