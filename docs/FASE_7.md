# Fase 7 · Respaldos, monitoreo y recuperación

14 de diciembre de 2026. **NO APTO PARA PRODUCCIÓN.** La restauración cifrada se verificó con datos sintéticos. Faltan pruebas de la instalación institucional, almacenamiento externo, correo, carga y recuperación en infraestructura independiente.

## Controles y archivos

| Componente | Cambio y alcance |
| --- | --- |
| deploy/backup/backup.sh | Al arrancar y aproximadamente cada 24 horas genera un dump lógico PostgreSQL y un tar de media. Cifra los flujos con age. Publica el directorio UTC al terminar los dos archivos y comprobar los SHA-256. Los intentos incompletos quedan ocultos bajo .pendiente- para revisión. No se borran copias. Se limita la espera de conexión y de bloqueos del dump. |
| deploy/backup/salud.sh, deploy/backup/Dockerfile, deploy/backup/.dockerignore, docker-compose.yml | El control rápido examina la última carpeta publicada, marca, manifiesto y dos archivos regulares no vacíos. Rechaza marcas futuras y de 25 horas o más. No recalcula los hashes cada minuto. |
| deploy/health.py | La sonda web utiliza el rol Django para SELECT 1, consulta login y exige respuesta de ClamAV. El estado unhealthy por sí solo no reinicia procesos. |
| tools/continuidad.py | Verifica integridad y antigüedad, copia a un montaje separado o prepara una restauración en directorio nuevo. Rechaza listas de archivos inesperadas, enlaces del tar, rutas fuera del destino y destinos de recuperación ocupados. No se conecta a una base de datos. |
| tools/monitor.py, deploy/continuidad.cron.example, .gitattributes | Plantilla Linux con vigilancia cada cinco minutos y réplica de la última copia cada hora. Comprueba HTTPS, login, presencia de HSTS, caducidad TLS a 14 días, espacio libre inferior a 15 %, montaje y antigüedad. Informa en JSON y permite avisar por sendmail. |
| common/management/commands/verificar_adjuntos.py | Lee referencias vigentes e históricas y compara SHA-256 con cada archivo. Falla ante ausencias, hashes vacíos o incorrectos. No modifica registros ni detecta archivos sin referencia. |
| tools/pruebas_pg.py, common/test_continuidad.py, tools/validar_compose.py, tools/prueba_docker.sh, .github/workflows/calidad.yml | Ensayo de recuperación cifrada, diez pruebas adicionales, validación del modelo de Compose y sonda de backup en la prueba de Docker. CI queda configurada para usar age y PostgreSQL 16. |

## Preparación institucional

1. Designar responsables de infraestructura, base, seguridad y aceptación jurídica. Acordar cuánto dato y tiempo de servicio se puede perder. La frecuencia diaria puede perder hasta un ciclo más la duración del trabajo y las demoras de réplica. Un fallo prolongado supera esa ventana. No se garantiza RPO ni RTO. Para objetivos menores evaluar archivado WAL, recuperación a un instante y almacenamiento versionado coordinado.
2. Seguir la fase 4 para los montajes y roles. Preparar almacenamiento exclusivo para respaldos, con espacio para copias completas y parciales. Mantener la identidad privada age en custodia separada y probada, con acceso controlado y recuperación de emergencia. Solo el destinatario público se entrega a Compose. Conservar claves anteriores mientras existan copias asociadas.
3. Provisionar un montaje independiente en otro dominio de fallo, restringido al operador de copias. El verificador exige un punto de montaje para evitar escribir localmente cuando se desconecta. Esto no demuestra separación física ni inmutabilidad. Activar protección contra borrado o versionado externo y una copia desconectada. Conservar una referencia autenticada del manifiesto en almacenamiento independiente. Los hashes locales detectan corrupción accidental, pero no acreditan procedencia.
4. Fuera del repositorio guardar de forma protegida imágenes, configuración, permisos, claves de Django y procedimientos de rotación. El dump no incluye roles globales, contraseñas de PostgreSQL, certificados, claves privadas ni configuración del host. El tar contiene información judicial y requiere la misma clasificación que la base.
5. Designar una política institucional de retención y bloqueo legal antes de purgar cualquier copia. Dimensionar el espacio según crecimiento, tamaño real y duración exigida. Revisar intentos parciales y respaldos no replicados después de interrupciones. La automatización replica la copia más reciente, no rellena huecos pasados.

## Operación y alertas

El operador debe disponer de Python 3.12 o posterior. Desde la raíz del proyecto y con las rutas de ejemplo sustituidas, ejecutar en un entorno de ensayo las siguientes comprobaciones.

```bash
python3 tools/continuidad.py verificar /srv/judicial/backups
python3 tools/continuidad.py replicar /srv/judicial/backups /mnt/judicial-externo
python3 tools/continuidad.py verificar /mnt/judicial-externo
python3 tools/monitor.py vigilar --host judicial.example.invalid --local /srv/judicial/backups --externo /mnt/judicial-externo --media /srv/judicial/media
```

La salida 0 indica éxito. Un error de réplica o integridad requiere conservar la última copia buena y revisar inmediatamente montaje, capacidad y permisos. La ejecución horaria verifica origen y réplica con lectura completa, incluso si ya existe la copia. Medir el coste de E/S y ajustar la frecuencia si procede.

Antes de instalar la plantilla cron, sustituir todos los valores de ejemplo, validar que la ruta externa es el punto de montaje, crear el directorio de bloqueo privado y configurar el MTA local. Usar una cuenta sin privilegios con lectura del origen y escritura en la réplica. Probar la entrega a un buzón aprobado. Sin --avisar no se envían mensajes. La plantilla registra usando logger, con etiquetas judicial-vigilancia y judicial-replica. Puede repetir avisos mientras persista un problema.

Centralizar estos registros y los estados de Docker en el colector institucional con acceso restringido. Configurar una alerta externa si faltan dos informes consecutivos de vigilancia o la réplica no termina en la ventana acordada. Revisar el estado de cada servicio con docker compose ps y las sondas. La vigilancia del mismo servidor no detectará por sí sola su apagado. El colector remoto, el supervisor independiente y la entrega de correo no se instalaron.

## Recuperación por incidente

1. Registrar inicio UTC, incidente, responsables, última escritura conocida y copia elegida. En caso de compromiso aislar el origen, preservar evidencia y obtener autorización para el corte. No sobrescribir el servicio afectado. Verificar origen confiable, manifiesto externo y fecha. La preparación admite copias históricas seleccionadas expresamente.
2. Usar una máquina aislada, sin credenciales de producción y con almacenamiento cifrado privado con cuota. Prever espacio para dump, tar y archivos extraídos. Instalar age y utilidades PostgreSQL compatibles en PATH. La ruta final debe ser nueva y su padre debe existir. Fuera del host productivo ejecutar, por ejemplo,

```bash
python3 tools/continuidad.py preparar /mnt/judicial-externo/20261214T000000Z /volumen-privado/ensayo --identidad /custodia/recuperacion.key
```

3. El comando verifica hashes, descifra, solicita el índice a pg_restore y extrae media sin enlaces. El resultado contiene datos en claro. El índice no sustituye una restauración completa. Un dump puede ejecutar SQL del origen. Aceptar solo copias de procedencia verificada.
4. Crear un clúster aislado y una base vacía. Provisionar roles de la fase 3 con credenciales de recuperación independientes y configurar el rol migrador como propietario de los objetos restaurados. Verificar identidad, host, puerto y base explícitamente antes de proceder. El ejemplo requiere variables exclusivas del ensayo y un archivo de contraseña privado.

```bash
pg_restore --host="${HOST_ENSAYO:?}" --port="${PUERTO_ENSAYO:?}" --username=judicial_migrador --dbname="${BASE_ENSAYO:?}" --exit-on-error --single-transaction --no-owner --no-privileges /volumen-privado/ensayo/db.dump
```

5. Montar la copia recuperada de media para la aplicación de ensayo, revisar propietario y permisos y usar la misma versión que generó el respaldo. Comprobar migraciones, aplicar configurar_permisos con el migrador, verificar_rol con judicial_app y ejecutar python manage.py verificar_adjuntos. Conciliar conteos de expedientes, historial, auditoría, documentos y versiones con una fuente independiente. La base y media se capturan consecutivamente. Podrían quedar archivos adicionales durante escrituras concurrentes. No eliminarlos automáticamente.
6. Ante inconsistencias detener el corte y probar otra copia en un destino nuevo. Validar sesiones, contraseñas y cuentas de emergencia. Invalidar sesiones restauradas y rotar credenciales según el incidente antes de reabrir. Verificar lectura, escritura controlada, restricciones de roles y descargas. Requerir aceptación técnica y jurídica y registrar tiempo total y pérdida observada.
7. Redirigir tráfico solo con autorización, conservar el origen aislado y comprobar la primera copia posterior al corte. Si falla, detener escrituras y reconciliar los cambios antes de volver a una versión previa. Evitar dos orígenes simultáneos de escritura. Proteger el material de ensayo hasta su disposición autorizada.

## Evidencia local

- PostgreSQL 18 temporal y age 1.4.0. Se generó una identidad efímera, un expediente sintético y un PDF con una versión anterior. El ensayo cifró el dump y el tar, preparó los archivos, restauró en otra base temporal y comprobó dos referencias SHA-256 y un registro sintético. Pasaron las seis denegaciones de escritura y 126 de 126 pruebas. El ensayo utilizó un administrador del clúster temporal para restaurar. La restauración como migrador en PostgreSQL 16 queda pendiente.
- SQLite temporal. 122 aprobadas y cuatro específicas de PostgreSQL omitidas. Se probaron copias caducadas, parciales, alteradas, réplica idempotente, destinos ocupados, extracción segura, hashes y fallos simulados de montaje, disco, TLS, HSTS y notificación.
- Tres pruebas de configuración Compose aprobadas. Ruff sin incidencias en las reglas del proyecto. Sin migraciones pendientes de generar. Se verificó la sintaxis Bash de tres scripts y el YAML de CI. Sonda web ensayada con SQLite y simulaciones HTTP y ClamAV.
- No se ejecutaron contenedores, cron, correo real, réplica a otra infraestructura ni conmutación del servicio. El ensayo de cifrado usa herramientas reales desde Python y reproduce el formato de copia. No ejecuta el productor Alpine. No se modificaron bases, cuentas ni medios reales.

Para repetir en un entorno de pruebas Linux con binarios instalados, ejecutar `python tools/pruebas_pg.py /usr/lib/postgresql/16/bin --age-dir /usr/bin`. No acepta una URL de base externa. Para la prueba de contenedores seguir las precauciones de la fase 4.

Referencias de [pg_dump](https://www.postgresql.org/docs/16/app-pgdump.html), [pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html), [age](https://github.com/FiloSottile/age) y [manejo seguro de archivos tar](https://docs.python.org/3/library/tarfile.html).
