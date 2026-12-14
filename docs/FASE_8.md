# Fase 8 · Dictamen de salida a producción

> Nota histórica. Las pruebas anteriores de segundo factor corresponden a una versión retirada. Rige el [acceso con contraseña](ACCESO.md).

**NO APTO PARA PRODUCCIÓN** · 14 de diciembre de 2026

Base de la revisión en Git `975cd88e6733054fdce3704247ea16b49ad6e113` y cambios locales de esta fase. Se evaluó el repositorio y se usaron cuentas, secretos, archivos y clústeres temporales. No hubo conexión a una base institucional, modificación de cuentas existentes, activación de cron, envío de correo ni despliegue.

La aplicación superó las comprobaciones locales con la versión principal de PostgreSQL solicitada. El riesgo de operación sigue abierto. Falta verificar la imagen final en Linux, el perímetro HTTPS, el antivirus real y la recuperación en infraestructura independiente. El informe no certifica una instalación existente.

## Cambios de cierre

| ID | Nivel y estado | Ubicación, evidencia y decisión |
| --- | --- | --- |
| F8-01 | ALTO · corregido en el repositorio | requirements.txt línea 2 y deploy/requirements.lock línea 7. PyPI devolvió siete avisos con cinco CVE distintos para Django REST Framework 3.17.1. Se actualizaron la versión y el hash a 3.18.3. La instalación de ensayo fue aislada. Se requiere reconstruir y verificar cada imagen antes del uso. |
| F8-02 | MEDIO · cubierto en el ensayo | tools/validar_produccion.py y tools/pruebas_pg.py. Las pruebas habituales desactivan controles en test_settings. Ahora un proceso independiente usa gestion_procesos.config.production con secretos en archivos, conexión local al clúster de ensayo, rol judicial_app y destinos temporales para media, estáticos y logs. El flujo de calidad invoca esta validación mediante pruebas_pg.py. |
| F8-03 | MEDIO · cubierto en la configuración | tools/validar_compose.py. Dos pruebas nuevas comprueban redes, privilegios, roles, origen de credenciales, migrador, persistencia y lectura restringida. Solo inspeccionan el modelo generado por Compose. |

### Dependencias

Se contrastaron los hashes de las 18 distribuciones fijadas con los metadatos de PyPI. En el conjunto inicial solo Django REST Framework devolvió avisos vigentes en esa consulta. CVE-2026-73228 y CVE-2026-73229 figuran corregidos en 3.17.2. CVE-2026-114136, CVE-2026-114137 y CVE-2026-114138 figuran corregidos en 3.18.2. La versión elegida 3.18.3 incorpora las correcciones y un ajuste posterior de compatibilidad. Su rueda se instaló comprobando el hash. No se estableció la exposición concreta a todos los avisos ni se realizaron pruebas de explotación. La consulta no cubre paquetes del sistema operativo, bibliotecas nativas, contenido CDN ni todas las fuentes de avisos.

Referencias de [PyPI para 3.17.1](https://pypi.org/pypi/djangorestframework/3.17.1/json), [PyPI para 3.18.3](https://pypi.org/pypi/djangorestframework/3.18.3/json) y [notas oficiales de Django REST Framework](https://www.django-rest-framework.org/community/release-notes/).

## Evidencia de ejecución

Pruebas locales en Windows, Python 3.14, Django 6.0.11, Django REST Framework 3.18.3, PostgreSQL portátil 16.16 y age 1.4.0. Se verificó la firma de postgres.exe. La imagen objetivo utiliza Linux, Python 3.12 y PostgreSQL 16 Alpine. El ensayo local cierra la diferencia de versión principal de PostgreSQL y deja abierta la de plataforma.

| Control | Estado | Resultado comprobado |
| --- | --- | --- |
| Integración PostgreSQL | CUMPLE | 126 aprobadas de 126, sin omisiones. Migraciones sobre clúster efímero, verificación de permisos, seis escrituras denegadas, concurrencia y consultas. |
| SQLite | CUMPLE | 122 aprobadas y cuatro omitidas por depender de PostgreSQL. Las suites comparten casos y no se suman como pruebas distintas. |
| Cobertura combinada | CUMPLE | SQLite 81,18 % y PostgreSQL 83,17 %. Superan los límites del proyecto de 75 % y 80 %. Por motor se consideraron 2885 sentencias y 632 salidas de decisión. No incluye herramientas, plantillas ni el subproceso de producción. |
| Django en modo producción | CUMPLE PARCIALMENTE | check --deploy produjo únicamente security.W005 y security.W021. HSTS se verificó por un año para el host. No se extendió a subdominios ni se pidió precarga. Requiere decisión del propietario del dominio tras inventariar HTTPS. |
| Sesión y API | CUMPLE | Con el cliente Django se verificaron redirección a HTTPS, rechazo de host inválido y POST sin CSRF, cookies Secure, HttpOnly, SameSite y prefijo __Host-, TOTP, acceso al panel, API denegada antes de verificar y tras logout. Los 400, 403 y 404 de estos casos son resultados esperados. |
| Archivos y cabeceras | CUMPLE PARCIALMENTE | collectstatic generó el manifiesto, WhiteNoise sirvió CSS, la ruta privada de prueba devolvió 404 y se comprobaron HSTS, CSP, nosniff, DENY y no-store. Falta verificar Nginx y navegador reales. |
| Recuperación | CUMPLE PARCIALMENTE | Cifrado y descifrado age, pg_restore en otra base efímera, registro sintético y dos referencias SHA-256 de PDF vigente e histórico. Se usó el administrador temporal para restaurar. Falta repetir con el migrador, el productor real y almacenamiento independiente. |
| Docker Compose | CUMPLE PARCIALMENTE | Cinco pruebas aprobadas con Compose 5.8.1. No se encontró motor Docker local. No se ejecutaron build, up ni pruebas de reinicio. |
| Calidad | CUMPLE | Ruff sin infracciones de las reglas configuradas. makemigrations --check --dry-run sin diferencias. git diff --check sin errores. |
| Historial de secretos | NO VERIFICADO | El listado actual no mostró archivos de entorno reales, claves, volcados ni medios en las rutas privadas comprobadas. Esto no confirma rotación de secretos históricos ni ausencia de credenciales en todo el historial. |
| Operación institucional | NO VERIFICADO | No se comprobaron servidor final, CI remota, correo real, retención, alertas independientes, mantenimiento de firmas, conmutación, rendimiento bajo carga ni aceptación jurídica. |

La [lista oficial de despliegue de Django](https://docs.djangoproject.com/en/6.0/howto/deployment/checklist/) complementa las pruebas automáticas. Consultar también el [ciclo de soporte de PostgreSQL](https://www.postgresql.org/support/versioning/).

## Orden de cierre y criterios de aceptación

Todos los puntos siguientes permanecen abiertos. La prioridad P0 impide autorizar el despliegue. P1 requiere evidencia o una decisión de riesgo documentada antes de abrir el servicio. La falta de evidencia se clasifica como riesgo potencial.

| ID | Prioridad y nivel | Responsable, ubicación y riesgo | Evidencia necesaria |
| --- | --- | --- | --- |
| F8-04 | P0 ALTO | Infraestructura. Dockerfile, deploy/backup/Dockerfile, docker-compose.yml. Una imagen que no arranca o no accede a volúmenes puede interrumpir el servicio. | Ejecutar tools/prueba_docker.sh en una VM Linux amd64 desechable aislada. Registrar imágenes, versiones, resultados CI, análisis de componentes y estado de los servicios. Comprobar permisos, reinicio, persistencia, firmas y actualización. El paquete age de Alpine aún se resuelve durante la compilación. |
| F8-05 | P0 ALTO | Seguridad. deploy/nginx.conf, gestion_procesos/config/production.py y deploy/health.py. Riesgos de exposición, certificado vencido o documentos sin análisis efectivo. | Verificar cadena y renovación TLS, acceso solo por el proxy, cookies en navegador, CSRF, carga de un PDF sintético con ClamAV real y rechazo durante indisponibilidad. Confirmar custodia y rotación de secretos. |
| F8-06 | P0 ALTO | DBA e infraestructura. deploy/backup, tools/continuidad.py y tools/monitor.py. Pérdida de expedientes o indisponibilidad prolongada ante fallo del host. | Ejecutar [fase 7](FASE_7.md) con réplica fuera del host, restauración completa independiente, rol migrador, conciliación documental, alertas recibidas y tiempos medidos frente a RPO y RTO aprobados. |
| F8-07 | P1 ALTO | Operaciones. deploy/continuidad.cron.example y docker-compose.yml. Un host único sigue siendo un punto de fallo. | Aprobar capacidad, retención y continuidad. Medir carga representativa, latencias, errores, uso de disco y conexiones. Probar alertas externas por ausencia de informes, pérdida de servicio y espacio insuficiente. |
| F8-08 | P1 MEDIO | Área jurídica y responsable de accesos. usuarios/admin.py y usuarios/middleware.py. Posibles permisos heredados y cambios de flujo. | Revisar cuentas y perfiles, recorrer la [matriz de fase 5](FASE_5.md), confirmar recuperación asistida y pérdida de segundo factor, aprobar plazos y registrar aceptación por rol. |

No se recomienda activar HSTS para todos los subdominios sin verificar su compatibilidad. Una vez cerrados los puntos anteriores, repetir la validación sobre la misma imagen que se va a publicar, identificar su digest y adjuntar resultados, fecha y responsables a la autorización de cambio. Si falla un control, detener el corte y conservar la última instalación recuperable.

## Repetición aislada

Usar un entorno de pruebas con las dependencias actualizadas y las herramientas de [fase 6](FASE_6.md). En Linux amd64 con Python 3.12 instalar las ruedas de deploy/requirements.lock con --require-hashes. La herramienta PostgreSQL crea un clúster nuevo en loopback, solo acepta rutas de binarios y llama al ensayo de producción internamente. Este ensayo crea una cuenta técnica sintética exclusivamente en el clúster temporal. No invocar la función interna contra una base existente.

```bash
export DJANGO_SETTINGS_MODULE=gestion_procesos.test_settings
python manage.py makemigrations --check --dry-run
python tools/validar_compose.py
export COVERAGE_FILE=.coverage.sqlite
python -m coverage run manage.py test common procesos usuarios catalogos core_api
python -m coverage report
export COVERAGE_FILE=.coverage.pg
python -m coverage run tools/pruebas_pg.py /usr/lib/postgresql/16/bin --age-dir /usr/bin
python -m coverage report --fail-under=80
```

No reutilizar los directorios ni los secretos del servidor institucional. Los informes HTML locales permanecen fuera de Git en .venv/fase8/html-finalpg y .venv/fase8/html-finalsqlite. Contienen código fuente.
