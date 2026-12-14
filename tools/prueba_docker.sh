#!/usr/bin/env bash
# Solo en una VM Linux amd64 desechable con Docker local y puerto 443 libre.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
dir=$(mktemp -d)
project="judicialqa$(openssl rand -hex 8)"
echo "Proyecto temporal $project en $dir"
export SECRETS_DIR="$dir/secrets" MEDIA_DIR="$dir/media" LOG_DIR="$dir/logs"
export BACKUP_DIR="$dir/backups" TLS_CERT_DIR="$dir/tls"
export ALLOWED_HOSTS=localhost DB_NAME=judicialqa BACKUP_RECIPIENT=pendiente
mkdir "$SECRETS_DIR" "$MEDIA_DIR" "$LOG_DIR" "$BACKUP_DIR" "$TLS_CERT_DIR"
# El directorio padre queda 0700. Los procesos solo ven sus montajes.
sudo chown 10001:10001 "$MEDIA_DIR" "$LOG_DIR" "$BACKUP_DIR"
for name in admin_password app_password migration_password backup_password django_key; do
    openssl rand -hex 48 > "$SECRETS_DIR/$name"
done
touch "$SECRETS_DIR/smtp_password"
chmod 0444 "$SECRETS_DIR"/*
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
    -addext subjectAltName=DNS:localhost -keyout "$TLS_CERT_DIR/privkey.pem" \
    -out "$TLS_CERT_DIR/fullchain.pem"
chmod 0755 "$TLS_CERT_DIR"
chmod 0444 "$TLS_CERT_DIR"/*.pem
touch "$dir/empty.env"
compose() {
    docker compose --env-file "$dir/empty.env" -p "$project" -f docker-compose.yml "$@"
}
compose config --quiet
compose build
compose run --rm --no-deps -T --entrypoint age-keygen backup > "$dir/age.key"
BACKUP_RECIPIENT=$(compose run --rm --no-deps -T --entrypoint age-keygen backup -y < "$dir/age.key")
test -n "$BACKUP_RECIPIENT"
compose up -d --wait --wait-timeout 1200
compose exec -T proxy nginx -t
compose exec -T backup /bin/sh /salud.sh
compose exec -T web python manage.py verificar_rol
compose exec -T web python manage.py migrate --check
request() {
    curl --noproxy '*' --cacert "$TLS_CERT_DIR/fullchain.pem" --max-time 15 \
        -sS -o /dev/null -w '%{http_code}' "https://localhost$1"
}
test "$(request /login/)" = 200
test "$(request /media/privado.pdf)" = 404
compose exec -T backup sh -ec 'cd "$(dirname "$(find /backups -name copia.ok | head -1)")"; sha256sum -c SHA256SUMS'
compose ps -a
echo "Prueba terminada. Descarte la VM temporal."
