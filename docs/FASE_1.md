# Fase 1 de seguridad institucional

14 de diciembre de 2026 · Revisión inicial 4a0b01d · Hallazgos CRIT-01 a CRIT-05 y ALT-01 a ALT-12.

**Producción bloqueada.** Se aplicaron controles en el repositorio. Siguen abiertas la revocación histórica, la instalación real y la validación completa de los contenedores. No se han migrado bases reales, modificado las credenciales locales ni reescrito Git. Ver [resultados de pruebas](RESULTADOS_FASE_1.md).

## Cambios por hallazgo

| Hallazgo | Problema y solución | Archivos |
|---|---|---|
| CRIT-01 | Autenticación y auditoría obligatorias en Excel, PDF general e individual. El alcance de exportación coincide con el de lectura. | procesos/views.py |
| CRIT-02 | Administradores con acceso general y abogados con expedientes asignados. La política cubre panel, detalle, búsquedas, partes, avisos, documentos, calendario y filtros REST. Los eventos independientes son personales para abogados. Tras una reasignación el antiguo responsable pierde el acceso aunque haya subido el archivo. Se retira el acceso directo a media incluso en desarrollo. | procesos/acceso.py, procesos/views.py, procesos/forms.py, procesos/context_processors.py, gestion_procesos/urls.py, common/mixins.py, usuarios/models.py |
| CRIT-03 | Se verifica perfil y expediente al leer y escribir. Se restringen campos, responsables y métodos. Se auditan descargas y renombrados. Se impide borrar expedientes desde el administrador. | core_api/permissions.py, core_api/viewsets.py, core_api/serializers.py, procesos/admin.py |
| CRIT-04 | Se excluyen archivos privados y se añade una revisión de cambios por GitHub Actions. El detector cubre nombres y asignaciones habituales. Su ejecución remota y la revocación histórica quedan pendientes. | .gitignore, .dockerignore, .github/workflows/secretos.yml, .env.example |
| CRIT-05 | Se separan inicializador, migrador, aplicación y lector de copias. El arranque web comprueba su rol y rechaza privilegios administrativos directos. | deploy/roles.sql, common/management/commands/verificar_rol.py, entrypoint.sh, docker-compose.yml |
| ALT-01 y ALT-02 | Compose fuerza DEBUG desactivado. Producción rechaza clave débil, contraseña insuficiente, usuario postgres y hosts vacíos o comodín global. Se retira la contraseña alternativa de Compose. | gestion_procesos/settings.py, docker-compose.yml, .env.example |
| ALT-03 | El puerto 5432 queda sin publicar y la red de datos se declara interna. | docker-compose.yml |
| ALT-04 | Se fijan Django 6.0.11 y Gunicorn 27.0.1. Se añaden pypdf 7.3.1, django-axes 9.1.0 y django-otp 1.8.1. | requirements.txt |
| ALT-05 | Alta y restablecimiento aplican validadores de Django con atributos de usuario y mínimo de 12 caracteres. Se protegen campos sensibles en reportes de errores. | usuarios/forms.py, usuarios/views.py, gestion_procesos/settings.py |
| ALT-06 | Bloqueo a los cinco fallos por cuenta o IP durante 15 minutos. TOTP obligatorio en producción para staff y administradores. El proxy reemplaza cabeceras de origen. La sesión pendiente solo permite verificar o salir. | usuarios/middleware.py, usuarios/views.py, usuarios/signals.py, gestion_procesos/settings.py, gestion_procesos/urls.py, templates/registration/otp.html, common/management/commands/alta_totp.py, deploy/nginx.conf |
| ALT-07 | Transacciones para usuarios, expedientes, estados y actuaciones. Las ediciones de estado registran el anterior. Al revertir una creación se intenta limpiar los adjuntos nuevos. | procesos/views.py, procesos/services/integridad.py, procesos/services/pdf_service.py, usuarios/views.py, core_api/viewsets.py |
| ALT-08 | Se bloquea la categoría para calcular el máximo numérico más uno y se exige unicidad por categoría. La migración se detiene si encuentra duplicados, sin alterar numeraciones. | procesos/services/integridad.py, procesos/models.py, procesos/migrations/0005_correlativo.py, procesos/admin.py, core_api/serializers.py |
| ALT-09 | Al retirar o sustituir se guarda una versión privada con ruta, metadatos, fecha y responsable. El archivo original permanece y el cambio de la fila activa es transaccional. | procesos/models.py, procesos/migrations/0006_version_documento.py, procesos/services/pdf_service.py, procesos/views.py |
| ALT-10 | Cargas y sustituciones pasan por controles de estructura, extensión, tamaño y cabecera. Producción exige resultado limpio de ClamAV antes de persistir. Se deshabilitan las escrituras documentales desde el administrador genérico. | procesos/services/pdf_service.py, procesos/admin.py, docker-compose.yml |
| ALT-11 | Web con UID/GID 10001 y sin capacidades adicionales. Nginx termina TLS en 443. La migración se ejecuta en un servicio separado. | Dockerfile, .gitattributes, deploy/nginx.conf, docker-compose.yml, entrypoint.sh |
| ALT-12 | Servicio de copias diarias de base y media, cifrado age, sumas y marcador final. Comprobaciones de BD, web, antivirus y antigüedad de copia. Pendientes validación integral, destino externo y alertas reales. | deploy/backup/Dockerfile, deploy/backup/backup.sh, deploy/health.py, docker-compose.yml, tools/pruebas_pg.py |

## Compatibilidad y decisiones sujetas a validación institucional

- Se conservan las rutas web. Los abogados pueden exportar sus expedientes. Las consultas ajenas se rechazan o devuelven listas vacías.
- El alta REST calcula el correlativo. La edición ordinaria no cambia de categoría. El administrador puede reasignar al responsable. No se admite trasladar tareas entre expedientes.
- Se retira DELETE de expedientes, actuaciones, tareas y documentos por REST. El historial es de incorporación sucesiva. Los documentos admiten alta, consulta, descarga y renombrado específico. El retiro y la sustitución se realizan en la web. Las rutas físicas quedan fuera del serializador.
- El retiro conserva los originales. Definir retención, acceso excepcional y eliminación autorizada. No se creó una interfaz de restauración de versiones. El almacenamiento y PostgreSQL no tienen una transacción distribuida. Tras una caída, conciliar archivos frente a documentos activos y versiones antes de cualquier limpieza.
- Se rechazan PDF cifrados, vacíos o ilegibles. Máximo de cinco activos y 10 MiB por archivo. Si el escáner falla se rechaza la carga en producción. El análisis no garantiza la ausencia de contenido peligroso.
- Los umbrales de contraseña y bloqueo son decisiones iniciales. Evaluar el límite de IP para usuarios con salida compartida. Las contraseñas anteriores no se han restablecido.
- Alta presencial mediante `python manage.py alta_totp USUARIO` en una terminal privada sin grabación con el titular. Registrar la semilla en el autenticador, verificar el código y cerrar la terminal. No enviar semillas por correo o chat. Establecer recuperación supervisada antes de habilitar el servicio.

## Despliegue de ensayo

1. **Contención.** Tratar los valores que estuvieron en Git como comprometidos. Identificar los servicios que los aceptaron, rotar o revocar en cada uno, invalidar sesiones y verificar el rechazo de los anteriores. Revisar clones, artefactos y accesos. Coordinar cualquier saneamiento del historial por separado.
2. **Copia y migración.** Preparar una copia aislada y ensayar la restauración. Revisar agrupaciones repetidas por categoría y número. Conciliar con autorización y registro de equivalencias. Las migraciones 0005 y 0006 se suman a las de Axes y OTP.
3. **Roles.** El inicializador SQL solo actúa en un volumen PostgreSQL vacío. En instalaciones previas el DBA debe preparar roles, titularidad del esquema, tablas y secuencias previas y sus permisos. Los privilegios predeterminados solo afectan objetos futuros del migrador. No borrar volúmenes para inicializar roles. Revisar pertenencias y privilegios efectivos.
4. **Secretos.** Configurar un archivo privado fuera del repositorio, con permisos restringidos. Usar valores aleatorios independientes para SECRET_KEY, POSTGRES_ADMIN_PASSWORD, MIGRATION_PASSWORD, DB_PASSWORD y BACKUP_PASSWORD. Generar 48 bytes aleatorios por valor, codificar en base64 URL y guardar en un gestor institucional. Los administradores del motor pueden leer variables de entorno. No publicar la salida expandida de Compose.
5. **Infraestructura.** Configurar DB_NAME, dominios concretos en ALLOWED_HOSTS y TLS_CERT_DIR con fullchain.pem y privkey.pem. Usar rutas externas absolutas. Dar al UID 10001 acceso restringido de escritura a media, logs, estáticos y BACKUP_DIR. Este último debe estar en un volumen independiente. BACKUP_RECIPIENT es la clave pública age. Custodiar la identidad privada fuera del servidor.
6. **Ensayo.** Validar con `docker compose --env-file RUTA_PRIVADA config --quiet`. En infraestructura desechable sin datos reales, construir con `docker compose --env-file RUTA_PRIVADA up -d --build`. Comprobar salud, migraciones, certificados, SMTP, permisos, alta TOTP, escaneo, límites y rechazo de conexiones directas. Solo 443 debe publicarse. La confianza en cabeceras exige que la web sea inaccesible directamente desde redes no confiables.
7. **Operación.** Configurar alertas externas para contenedores no saludables, espacio, firmas, copias, caducidad TLS y fallos de login. El servicio de copia se inicia al arrancar y espera 24 horas tras cada ejecución. No incluye purga automática. Definir RPO, RTO, retención y supervisión.

## Recuperación y reversión

Seleccionar una copia completa con `copia.ok`. En una máquina aislada, verificar
`sha256sum -c SHA256SUMS` y comprobar la procedencia del manifiesto. Descifrar cada
archivo con `age -d -i IDENTIDAD -o SALIDA ARCHIVO.age`. Restaurar el dump mediante
`pg_restore --exit-on-error --no-owner --no-privileges -d BASE_VACIA db.dump` como
migrador. Inspeccionar el tar y extraerlo en un directorio privado vacío. Reconciliar
rutas, versiones y hashes SHA-256, controlar permisos y probar descargas con distintos
perfiles. Las copias de BD y medios son consecutivas. Pueden aparecer archivos adicionales.
Registrar duración, fecha efectiva de los datos y diferencias antes de permitir acceso.

Para revertir, suspender escrituras, preservar datos posteriores al corte y volver
al conjunto compatible de aplicación, base y medios previamente ensayado. No revertir
la tabla de versiones ni sobrescribir archivos sin preservar los registros de recuperación.
No reabrir una versión anterior con las vulnerabilidades de acceso conocidas.

## Referencias

- [Django 6.0.11](https://docs.djangoproject.com/en/6.0/releases/6.0.11/)
- [Soporte de Gunicorn](https://github.com/benoitc/gunicorn/security/policy)
- [Permisos de DRF](https://www.django-rest-framework.org/api-guide/permissions/)
- [Configuración de Axes](https://django-axes.readthedocs.io/en/latest/4_configuration.html)
- [Inicialización de PostgreSQL](https://hub.docker.com/_/postgres)
- [Respaldos de PostgreSQL 16](https://www.postgresql.org/docs/16/backup.html)
- [Orden de arranque en Compose](https://docs.docker.com/compose/how-tos/startup-order/)
