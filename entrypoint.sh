#!/bin/sh
set -eu
umask 027
if [ "$1" = migrar_y_autorizar ]; then
    python manage.py migrate --noinput
    exec python manage.py configurar_permisos
fi
if [ "$1" = gunicorn ]; then
    python manage.py verificar_rol
    python manage.py migrate --check
    python manage.py collectstatic --noinput
fi
exec "$@"
