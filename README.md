# Sistema de Gestión de Procesos Judiciales — GADP Potosí

Sistema en Django para que la Gobernación Autónoma Departamental de Potosí administre sus
procesos judiciales: expedientes, historial de actuaciones, acciones futuras, documentos
adjuntos y un calendario de audiencias/vencimientos.

> **Inicio de sesión vigente.** Todos los perfiles usan usuario y contraseña. Consulte la
> [actualización de una VM existente](docs/ACCESO.md). Las referencias de auditorías anteriores
> a la verificación por aplicación corresponden a la versión retirada.
>
> **Fase 8 · NO APTO PARA PRODUCCIÓN.** El [informe de cierre](docs/FASE_8.md) resume las pruebas con
> PostgreSQL 16, la actualización de Django REST Framework y los controles operativos pendientes.
>
> **Fase 7 de continuidad**. Consulte el [procedimiento de respaldo, alertas y recuperación](docs/FASE_7.md).
> La réplica y el aviso por correo requieren configuración externa. No se activan al iniciar Compose.
>
> **Fase 6 de calidad**. Consulte las [pruebas aisladas, cobertura y controles de integración continua](docs/FASE_6.md).
>
> **Fase 5 de acceso institucional**. Consulte la [matriz de roles y recuperación](docs/FASE_5.md).
> Requiere migración y actualización de permisos. Las sesiones anteriores deben volver a autenticarse.
>
> **Fase 4 de Docker**. Antes de arrancar Compose consulte la [guía de despliegue y validación](docs/FASE_4.md).
> Cambian los secretos y las rutas de datos. La prueba integral en Docker sigue pendiente.
>
> **Fase 3 de PostgreSQL**. Lea la [matriz de privilegios, migraciones y mediciones](docs/FASE_3.md).
> La instalación institucional requiere aplicar los permisos con el migrador y comprobar
> el rol web. Los usuarios se desactivan y los históricos se conservan.
>
> **Fase 2 de seguridad**. Revise la [configuración por ambiente y las pruebas](docs/FASE_2.md).
> Producción exige variables inyectadas. El archivo local solo se usa en desarrollo.
>
> **Fase 1 de seguridad**. Consulte [los cambios y requisitos](docs/FASE_1.md)
> y [las pruebas](docs/RESULTADOS_FASE_1.md) antes de actualizar. No ejecute Compose
> sobre volúmenes existentes sin preparar roles, migraciones y respaldos.

## Requisitos

- Python 3.12+ (probado con 3.14)
- PostgreSQL 14+
- pip / venv

## Instalación local

```bash
git clone <url-del-repositorio>
cd SistemasProcesosJudiaciales

python -m venv venv
venv\Scripts\activate          # en Windows
# source venv/bin/activate     # en Linux/Mac

pip install -r requirements.txt
```

Copia `.env.example` a `.env` y completa los valores (ver la sección de abajo). Como mínimo,
para desarrollo local necesitas una clave aleatoria exclusiva, `DEBUG=True` y credenciales
de un rol PostgreSQL de desarrollo con acceso a una base vacía propia. Conserva cualquier
`.env` existente. Los comandos de copia solo corresponden a una instalación nueva.

```bash
copy .env.example .env         # en Windows
# cp .env.example .env         # en Linux/Mac
```

Crea la base de datos en PostgreSQL (el nombre debe coincidir con `DB_NAME` en tu `.env`), luego:

```bash
python manage.py migrate
python manage.py seed_catalogos      # carga categorías y estados iniciales
python manage.py createsuperuser     # tu primer usuario administrador
python manage.py runserver
```

Abre `http://127.0.0.1:8000/`.

## Variables de entorno

Consulte [`.env.example`](.env.example) y los [requisitos de producción](docs/FASE_2.md). El `.env` real
**nunca se sube a git** (ver `.gitignore`) porque contiene contraseñas y claves.

| Variable | Para qué sirve |
|---|---|
| `SECRET_KEY` | Clave interna de Django (firma de sesiones, tokens). Debe ser secreta y distinta por entorno. |
| `DEBUG` | `True` en desarrollo (muestra errores detallados), `False` en producción. |
| `ALLOWED_HOSTS` | Dominios/IPs desde los que se puede servir el sitio. |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Conexión a PostgreSQL. |
| `ADMIN_EMAIL` | Si lo configuras, recibes un correo automático cuando ocurre un error 500 en producción. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | Datos del servidor SMTP para poder enviar ese correo. Si los dejas vacíos, el sistema funciona igual, solo no manda avisos por correo. |

## Roles del sistema

- **Administrador** (`is_superuser` de Django): gestiona usuarios y tiene acceso total.
- **Admin jurídico** (`Perfil.rol = ADMIN`): gestiona catálogos y todos los procesos.
- **Abogado** (`Perfil.rol = ABOGADO`): solo ve/edita los procesos que tiene asignados.

## Estructura del proyecto

- `gestion_procesos/` — configuración global (settings, URLs raíz).
- `usuarios/` — login, roles, auditoría.
- `catalogos/` — tablas de referencia (categorías, juzgados, estados, partes).
- `procesos/` — el núcleo: expedientes, historial, acciones futuras, documentos, calendario.
- `core_api/` — API REST (Django REST Framework) sobre los mismos datos, pensada para futuras
  integraciones (dashboards, notificaciones, otros sistemas).
- `common/` — utilidades compartidas entre apps (mixins).

## Pruebas

```bash
python manage.py test common procesos usuarios catalogos core_api --settings=gestion_procesos.test_settings
```

Sin un módulo de configuración impuesto por el entorno, el comando utiliza SQLite en
memoria y archivos temporales. La prueba de concurrencia requiere PostgreSQL. El
[procedimiento de integración](docs/RESULTADOS_FASE_1.md) usa un clúster desechable.

## Logs

En producción prepare el directorio privado `logs/` con permisos de escritura para Django.
Los registros de la aplicación usan metadatos limitados en consola y en `logs/django.log`.
Para alertas por correo configure `ADMIN_EMAIL`, remitente y SMTP con STARTTLS.

## PostgreSQL

Las pruebas locales usan una base independiente. Fuera de Compose, la configuración de producción
exige TLS con verificación del servidor por defecto. El servicio web de Compose usa la red privada
local sin cifrado PostgreSQL. Ver [procedimiento de ensayo y límites](docs/FASE_3.md).

## Despliegue institucional

Siga el [procedimiento de ensayo](docs/FASE_1.md#despliegue-de-ensayo).
La validación de la infraestructura completa sigue pendiente. Consulte los expedientes y documentos
únicamente por las vistas autorizadas.
