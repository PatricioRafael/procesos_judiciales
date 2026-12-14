import http.client
import os
import socket

import django
from django.db import DatabaseError, connection

django.setup()

# Usar la misma conexión y rol configurados para la aplicación.
try:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        if cursor.fetchone() != (1,):
            raise SystemExit(1)
except DatabaseError:
    raise SystemExit("postgres_no_disponible") from None
finally:
    connection.close()

web = http.client.HTTPConnection("127.0.0.1", 8000, timeout=4)
web.request("GET", "/login/", headers={
    "Host": os.environ["ALLOWED_HOSTS"].split(",")[0].strip(),
    "X-Forwarded-Proto": "https",
})
if web.getresponse().status != 200:
    raise SystemExit(1)
with socket.create_connection(("antivirus", 3310), timeout=4) as scanner:
    scanner.sendall(b"zPING\0")
    if scanner.makefile("rb").read(5) != b"PONG\0":
        raise SystemExit(1)
