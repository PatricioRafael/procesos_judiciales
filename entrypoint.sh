#!/bin/sh
set -e

echo "==> Esperando a que el servicio de base de datos PostgreSQL ($DB_HOST:$DB_PORT) este disponible..."

python << 'END'
import os
import sys
import time
import socket

host = os.environ.get('DB_HOST', 'db')
port_str = os.environ.get('DB_PORT', '5432')
try:
    port = int(port_str)
except ValueError:
    port = 5432

timeout = 60
start = time.time()

while True:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(2)
    try:
        s.connect((host, port))
        s.close()
        print(f"==> Conexion exitosa con PostgreSQL en {host}:{port}")
        break
    except (socket.error, socket.timeout):
        if time.time() - start > timeout:
            print(f"Error: Tiempo de espera agotado ({timeout}s) intentando conectar a {host}:{port}", file=sys.stderr)
            sys.exit(1)
        time.sleep(1)
END

echo "==> Aplicando migraciones de base de datos..."
python manage.py migrate --noinput

echo "==> Recolectando archivos estaticos..."
python manage.py collectstatic --noinput

echo "==> Iniciando servidor web..."
exec "$@"
