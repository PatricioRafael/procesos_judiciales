#!/usr/bin/env bash
# Actualiza una VM de ensayo existente. No inicializa otra base ni ejecuta migraciones.
set -euo pipefail
cd "$(dirname "$0")/.."
proyecto=${1:-}
if [[ ! $proyecto =~ ^judicialqa[0-9a-f]{16}$ ]]; then
    echo "Uso: bash tools/actualizar_qa.sh judicialqa<16 dígitos hexadecimales>" >&2
    exit 2
fi
web="$proyecto-web-1"
docker exec "$web" sh -ec 'test "$DB_NAME" = judicialqa && test "$ALLOWED_HOSTS" = localhost && test "$DEBUG" = False'
media=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/app/media"}}{{.Source}}{{end}}{{end}}' "$web")
dir=${media%/media}
if [[ $dir != /* || ! -f "$dir/empty.env" || ! -f "$dir/secrets/django_key" ]]; then
    echo "No se encontró la configuración original de la VM de prueba." >&2
    exit 1
fi
export DB_NAME=judicialqa ALLOWED_HOSTS=localhost MEDIA_DIR="$media" LOG_DIR="$dir/logs"
export SECRETS_DIR="$dir/secrets" BACKUP_DIR="$dir/backups" TLS_CERT_DIR="$dir/tls"
BACKUP_RECIPIENT=$(docker exec "$proyecto-backup-1" printenv BACKUP_RECIPIENT)
export BACKUP_RECIPIENT
compose() {
    docker compose --env-file "$dir/empty.env" -p "$proyecto" -f docker-compose.yml -f deploy/qa-local.yml "$@"
}
compose config --quiet
compose build web migrate
compose run --rm --no-deps migrate python manage.py migrate --check
compose up -d --no-build --pull never --no-deps --force-recreate --wait --wait-timeout 120 proxy
[[ $(docker port "$proyecto-proxy-1" 8443/tcp) == "127.0.0.1:443" ]]
compose run --rm --no-deps migrate python manage.py configurar_permisos
compose up -d --no-build --pull never --no-deps --force-recreate --wait --wait-timeout 180 web
compose exec -T web python manage.py verificar_rol
compose exec -T web python manage.py shell -c 'from django.urls import resolve, Resolver404
try:
    resolve("/verificar/")
except Resolver404:
    print("Ingreso por usuario y contraseña habilitado.")
else:
    raise SystemExit("Todavía existe la ruta de verificación anterior.")'
compose ps -a
