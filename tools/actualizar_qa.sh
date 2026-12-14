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
docker exec "$web" sh -ec 'test "$DB_NAME" = judicialqa && test "$DB_USER" = judicial_app'
media=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/app/media"}}{{.Source}}{{end}}{{end}}' "$web")
dir=${media%/media}
if [[ $dir != /* || ! -f "$dir/empty.env" || ! -f "$dir/secrets/django_key" ]]; then
    echo "No se encontró la configuración original de la VM de prueba." >&2
    exit 1
fi
# Reutilizar los datos existentes sin iniciar otro PostgreSQL.
db="$proyecto-db-1"
volumen=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Name}}{{end}}{{end}}' "$db")
[[ $volumen == "${proyecto}_postgres_data" ]]
export JUDICIAL_MEDIA="$media" JUDICIAL_CLAVES="$dir/claves-web" JUDICIAL_BASE_EXISTENTE=1
install -d -m 0755 "$JUDICIAL_CLAVES"
for clave in app_password django_key migration_password; do
    install -m 0444 "$dir/secrets/$clave" "$JUDICIAL_CLAVES/$clave"
done
compose() {
    docker compose --env-file "$dir/empty.env" -p "$proyecto" -f docker-compose.yml "$@"
}
compose config --quiet
compose build web
compose run --rm -T --no-deps web python manage.py migrate --check
for servicio in proxy backup antivirus; do
    nombre="$proyecto-$servicio-1"
    if docker inspect "$nombre" >/dev/null 2>&1; then
        [[ $(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$nombre") == "$proyecto" ]]
        docker stop -t 120 "$nombre"
    fi
done
compose up -d --no-build --no-deps --force-recreate --wait --wait-timeout 180 web
compose exec -T web python manage.py verificar_rol
compose ps
echo "Abra http://$(compose port web 8000)/login/ en Kali."
