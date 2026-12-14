# Sistema de Gestión de Procesos Judiciales

Proyecto personal para uso local por HTTP. Docker Compose ejecuta dos servicios, Django con Gunicorn y PostgreSQL 16. La dirección es **http://127.0.0.1:8000/login/** en el equipo que ejecuta Docker. El puerto de PostgreSQL permanece privado.

## Instalación nueva

Con Docker Engine y Compose v2 en Linux x86-64, desde la raíz del proyecto, ejecuta:

```bash
docker compose up -d --build --wait
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_catalogos
```

La cuenta y los catálogos se crean una sola vez. Para volver a iniciar usa `docker compose up -d`. Para detener usa `docker compose stop`. Consulta el estado con `docker compose ps` y los registros con `docker compose logs --tail 80 web db`.

No necesitas crear un archivo de configuración. Las credenciales internas se generan al inicializar PostgreSQL. El arranque de web aplica las migraciones con el rol migrador y después usa el rol de aplicación. Los volúmenes postgres_data, media y claves conservan la base, los adjuntos y las credenciales. Conserva los tres juntos. **No ejecutes docker compose down -v si quieres conservar los datos.**

Para cambiar valores opcionales, utiliza el archivo .env habitual. Los valores predeterminados son HTTP_PORT=8000, HTTP_TIME_ZONE=America/La_Paz y HTTP_IDLE_SECONDS=1800. Los datos de acceso se introducen por contraseña. HTTP no cifra el tráfico. No se ejecutan antivirus, certificados, proxy ni respaldos automáticos. Usa solo archivos confiables.

## Si ya tienes una VM anterior de Kali

La instalación nueva crea un proyecto independiente. Para continuar con el proyecto temporal judicialqa original, conserva una copia de la VM y deja sus contenedores web y db en marcha. Desde la carpeta de esta versión ejecuta en su lugar:

```bash
sudo bash tools/actualizar_qa.sh judicialqaa0f347d8a02f544a
```

Usa el identificador de tu instalación si es otro. El script comprueba el volumen anterior, reutiliza sus credenciales y adjuntos, detiene los servicios extra y sustituye la aplicación web. No ejecuta migraciones pendientes en esa base. Conserva las rutas temporales originales de Kali, que pueden desaparecer al reiniciar el sistema operativo. No borres esas carpetas. Para detener y volver a iniciar los dos contenedores anteriores usa `docker stop` y `docker start` con sus nombres. El comando sin opciones `docker compose up` corresponde a la instalación nueva.

Desde Windows puedes abrir un túnel con `ssh -N -L 8000:127.0.0.1:8000 kali@IP_DE_LA_VM` y acceder por la misma dirección local.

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

Los informes anteriores en docs describen versiones históricas. Para el uso personal sigue este README.
