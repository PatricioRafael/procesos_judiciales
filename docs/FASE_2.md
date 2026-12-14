# Fase 2. Configuración segura de Django

14 de diciembre de 2026 · Revisión de partida `94e1f79`. No se cambiaron credenciales locales ni datos reales. No hay migraciones nuevas. Se mantienen los requisitos de la [fase 1](FASE_1.md).

## Selección del entorno

| Uso | Módulo | Origen y efectos |
|---|---|---|
| Desarrollo local | `gestion_procesos.config.development` | Lee el entorno y el archivo local de la raíz. Requiere DEBUG explícitamente activo. Correo a consola. Solo datos sintéticos. |
| Pruebas | `gestion_procesos.test_settings` | Clave efímera, SQLite en memoria, directorios temporales, correo en memoria. El script PostgreSQL sustituye la base por un clúster temporal. |
| Producción | `gestion_procesos.config.production` | Solo variables del proceso. Rechaza DEBUG activo y valores obligatorios ausentes. Nunca importa el archivo local por su cuenta. |
| Compatibilidad | `gestion_procesos.settings` | Exporta la configuración de producción. |

`gestion_procesos/config/base.py` agrupa aplicaciones, permisos, validación, plantillas y controles comunes.
`manage.py` selecciona pruebas para el comando test. Para comandos locales utiliza desarrollo
si DEBUG está habilitado. El argumento --deploy selecciona producción salvo que se haya impuesto
otro módulo. WSGI y ASGI usan producción por defecto. Compose fija producción para web y migrate.
No configurar el módulo de pruebas en servidores ni mantenerlo exportado en una consola operativa.

## Variables y valores de producción

| Variable | Criterio |
|---|---|
| DEBUG | False o ausente. True detiene la carga. |
| SECRET_KEY | Al menos 50 caracteres, 12 distintos y sin prefijo de desarrollo. Generar con un gestor de secretos y no reutilizar entre ambientes. |
| ALLOWED_HOSTS | Nombres DNS o IP concretos, separados por comas, sin esquema ni puerto. El primer nombre debe resolver como host permitido en la comprobación de salud. |
| CSRF_TRUSTED_ORIGINS | Vacío por defecto. Añadir solo orígenes HTTPS autorizados, sin ruta, comodín, credenciales ni barra final. Puede incluir puerto. No activa CORS. |
| DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT | Todos obligatorios. Puerto entre 1 y 65535, rol distinto de postgres y contraseña independiente de la clave de Django, de al menos 20 caracteres con 8 distintos. Se mantienen las restricciones del arranque web de fase 1. |
| CLAMAV_HOST | Obligatorio en producción. Compose usa antivirus. |
| TRUST_TLS_PROXY | False por defecto. True únicamente si un proxy aislado reemplaza las cabeceras de protocolo e IP. Compose lo activa para web. |
| HSTS_INCLUDE_SUBDOMAINS, HSTS_PRELOAD | False por defecto. La precarga requiere la inclusión de subdominios. |
| SESSION_IDLE_TIMEOUT | Segundos. Predeterminado 1800, mínimo 300 y máximo 28800. |
| ADMIN_EMAIL | Opcional. Si se define, exige destino y remitente válidos, servidor SMTP, puerto válido y STARTTLS. DEFAULT_FROM_EMAIL puede tomar el valor de EMAIL_HOST_USER. |

El archivo `.env.example` y `docker-compose.yml` reflejan estas opciones. Con Compose se debe usar
un archivo privado mediante --env-file. Fuera de Compose inyectar las variables en el servicio.
El arranque de producción requiere permisos de escritura para los logs y los estáticos. No imprimir
el entorno, el contenido de archivos de secretos ni la salida expandida de Compose.

## Controles y efectos observables

- **Sesiones.** Las cookies de sesión y CSRF de producción usan prefijo __Host-, Secure, HttpOnly, SameSite=Lax, ruta raíz y ningún Domain. Al desplegar, los usuarios con cookies anteriores deberán iniciar sesión de nuevo. La opción Recordarme conserva su función de persistencia, sujeta al límite de inactividad. La siguiente petición expira una sesión sin marca temporal o fuera de plazo. La actividad de peticiones dinámicas renueva la marca. Los estáticos quedan fuera. Los clientes de JavaScript deben utilizar el token CSRF renderizado.
- **Transporte.** Redirección HTTPS, HSTS de un año para el host actual, protección de marcos, nosniff, política de referente del mismo origen y restricción de cámara, micrófono y geolocalización. No se activa CORS. Los clientes deben entrar directamente por HTTPS al puerto 443 con el proxy actual.
- **HSTS.** La fase 1 incluía subdominios y precarga de forma automática. Ahora la configuración predeterminada produce W005 y W021. No se silencian. Confirmar que todos los subdominios pueden mantener HTTPS antes de extender HSTS. Activar precarga solo tras revisar ese compromiso. Habilitar la directiva no registra el dominio en una lista de navegadores. Un navegador puede conservar políticas previas hasta que venzan.
- **CSP.** Django 6 crea un nonce por respuesta. Los scripts locales se permiten y los scripts externos e internos de las vistas reciben el nonce. Los controladores onclick se sustituyeron por eventos registrados en JavaScript. Se bloquean objetos, marcos externos sobre el sitio y acciones de formularios hacia otros orígenes. Continúan los estilos en línea y fuentes externas por compatibilidad. La disponibilidad e integridad de CDN, incluida Litepicker, requieren revisión independiente.
- **Archivos.** STORAGES activa el manifiesto con compresión de WhiteNoise en producción. Ejecutar collectstatic antes de iniciar Gunicorn. Los archivos privados se mantienen separados y usan permisos restrictivos en sistemas compatibles. Las respuestas dinámicas incluyen no-store. WhiteNoise conserva la caché de estáticos versionados.
- **Errores.** El formateador de producción y el correo usan metadatos limitados a fecha, nivel, registrador, vista, estado y tipo de excepción. Se omiten mensajes crudos, argumentos, trazas y URL. Esto reduce el detalle diagnóstico. El control no abarca logs independientes de Nginx, Gunicorn, PostgreSQL ni la tabla de auditoría. La entrega SMTP real y la rotación multiproceso siguen pendientes de validación.

## Archivos afectados

- Configuración y arranque en `gestion_procesos/config/{__init__,base,development,production}.py`, `gestion_procesos/{settings,test_settings,wsgi,asgi}.py`, `manage.py`, `.env.example` y `docker-compose.yml`.
- Privacidad, alertas y expiración en `gestion_procesos/seguridad.py` y `usuarios/signals.py`.
- Eventos y nonces en `templates/base.html`, `templates/procesos/formulario.html`, `templates/procesos/listado.html` y `templates/procesos/detalle.html`.
- Pruebas en `common/test_configuracion.py` y `tools/pruebas_pg.py`. Documentación en este informe y `README.md`.

## Verificación

| Prueba | Resultado |
|---|---|
| PostgreSQL 18.6 temporal | 77 de 77 satisfactorias en 10,488 s. Verificados los roles y la restauración de un registro sintético. |
| SQLite temporal | 76 satisfactorias de 77. Se omite solo la prueba concurrente que requiere PostgreSQL. |
| Configuración local | check sin incidencias. makemigrations --check --dry-run en pruebas sin cambios. |
| Producción sintética | check --deploy muestra W005 y W021 con los valores predeterminados. Con ambas opciones HSTS activas no hubo advertencias. |
| WhiteNoise | collectstatic en directorio temporal. Login y escudo versionado respondieron HTTP 200. Recurso marcado public e immutable. |
| Plantillas | Node verificó sintaxis de cuatro bloques. Se comprobaron los nonces emitidos, su renovación y la ausencia de onclick. |
| Integración | Se importaron WSGI y ASGI. Se verificó estáticamente el YAML y la selección de producción para los dos servicios Django. |

Se agregaron diez pruebas de configuración y HTTP. Cubren rechazo de parámetros inválidos, aislamiento,
orígenes, proxy, manifiesto, archivos privados, correo filtrado, CSP, caché, cookies, CSRF, Host e inactividad.
Para repetir desde un entorno con los requisitos instalados, sin credenciales reales:

```powershell
python manage.py test common procesos usuarios catalogos core_api --settings=gestion_procesos.test_settings
python manage.py makemigrations --check --dry-run --settings=gestion_procesos.test_settings
python tools/pruebas_pg.py "C:\Program Files\PostgreSQL\18\bin"
```

En la estación de auditoría se utilizó el intérprete de venv con PYTHONPATH apuntando a .venv/fase1,
como en el [registro anterior](RESULTADOS_FASE_1.md). Para la comprobación productiva, inyectar
las variables de ensayo en una terminal independiente y ejecutar
`python manage.py check --deploy --settings=gestion_procesos.config.production`.

Antes de desplegar se requiere validar los certificados y la configuración efectiva del proxy,
realizar una prueba de navegador con CSP y recursos externos, confirmar SMTP, probar la imagen
Linux con PostgreSQL 16 y cerrar los pendientes de la fase 1. No se autoriza el paso a producción.

## Referencias

- [Configuración de Django 6](https://docs.djangoproject.com/en/6.0/ref/settings/)
- [CSP y nonces de Django](https://docs.djangoproject.com/en/6.0/howto/csp/)
- [Lista oficial de despliegue](https://docs.djangoproject.com/en/6.0/howto/deployment/checklist/)
- [WhiteNoise para Django](https://whitenoise.readthedocs.io/en/stable/django.html)
