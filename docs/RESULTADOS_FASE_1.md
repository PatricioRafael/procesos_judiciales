# Registro de verificación de la fase 1

> Nota histórica. Las pruebas anteriores de segundo factor corresponden a una versión retirada. Rige el [acceso con contraseña](ACCESO.md).

**Fecha de trabajo** 14 de diciembre de 2026. Revisión de partida `4a0b01d`. Ver [cambios y procedimiento de ensayo](FASE_1.md).

## Ejecución final

| Comprobación | Resultado | Alcance |
|---|---|---|
| Suite Django sobre PostgreSQL 18.6 | 67 de 67 satisfactorias en 12,752 s | Clúster temporal, SCRAM y loopback. Incluye inserciones simultáneas en la misma categoría. |
| Suite Django sobre SQLite en memoria | 66 satisfactorias y 1 omitida de 67 | Se omite únicamente la prueba de bloqueo específico de PostgreSQL. |
| Esquema y roles | Migración temporal y escritura satisfactorias | Inicialización SQL, creación de tablas por judicial_migrador, comprobación de judicial_app e inserción de una categoría. |
| Respaldo y restauración de BD | Satisfactorio en clúster temporal | pg_dump con judicial_respaldo, pg_restore a otra base vacía y lectura del registro sintético. No incluye archivos ni cifrado age. |
| Comprobaciones de despliegue | Sin incidencias ni comprobaciones silenciadas | Django 6.0.11 con DEBUG desactivado y valores sintéticos válidos. No certifica un servidor. |
| Configuración inválida | 4 rechazos esperados | Usuario postgres, contraseña corta, clave corta y comodín global de hosts. |
| Migraciones | Sin cambios pendientes de generar | makemigrations --check --dry-run en configuración de pruebas. |
| Python | 82 archivos analizados sin error sintáctico | AST de fuentes del repositorio, incluidos archivos nuevos. Python local 3.14.4. |
| Dependencias | Coinciden las versiones directas con requirements.txt | Verificación de metadatos del entorno aislado. No constituye un escaneo de vulnerabilidades. |
| Infraestructura | Validación estática parcial | YAML de Compose y GitHub Actions procesado. Se comprobó el único puerto publicado, la red interna y la separación de variables y roles. Bash -n sin errores en los dos scripts. |
| Git | Sin errores en git diff --check | Se comprobó la exclusión de .env, variantes, claves y respaldos. |

Se mantienen los 44 casos originales. Se actualizaron los adjuntos de prueba a PDF sintéticos
válidos y se consumen las respuestas de descarga para cerrar los archivos. Hay 22 casos nuevos
en `procesos/test_seguridad.py` y uno en `procesos/test_concurrencia.py`. Ejercitan lectura,
exportación, acceso ajeno, reasignación, permisos REST, perfiles inactivos, registro de estados,
reversión, conservación de documentos, numeración, bloqueo HTTP y segundo factor. La prueba
del antivirus simula respuestas limpia, rechazada e indisponible. No se empleó malware.

## Reproducción

En una instalación nueva, crear un entorno virtual y ejecutar `python -m pip install -r requirements.txt`.
Ejecutar la suite con `python manage.py test procesos usuarios catalogos core_api --settings=gestion_procesos.test_settings`.
Para PostgreSQL ejecutar `python tools/pruebas_pg.py RUTA_BINARIOS_POSTGRESQL` con el directorio de
binarios de una instalación confiable. El usuario del sistema debe poder ejecutar initdb.

En esta estación se instaló la actualización en el directorio ignorado `.venv/fase1`.
Para reproducir con el intérprete existente, usar una sesión PowerShell dedicada desde la raíz.

```powershell
$env:PYTHONPATH = (Resolve-Path .venv/fase1).Path
$env:DJANGO_SETTINGS_MODULE = "gestion_procesos.test_settings"
venv\Scripts\python.exe -B manage.py makemigrations --check --dry-run
venv\Scripts\python.exe -B manage.py test procesos usuarios catalogos core_api
venv\Scripts\python.exe -B tools/pruebas_pg.py "C:\Program Files\PostgreSQL\18\bin"
```

Cerrar esa terminal antes de operar otros ambientes. El módulo de prueba utiliza SQLite,
correo local en memoria, un directorio temporal y un hasher rápido exclusivo para pruebas.
Axes se activa explícitamente en el ensayo de bloqueo HTTP. No utilizar este módulo con un
servidor de aplicaciones.

El script PostgreSQL crea un clúster temporal con credenciales aleatorias, prueba los tres
roles y la restauración, ejecuta la suite y detiene su propio servidor. Django usa un usuario
QA para la base de pruebas desechable. El ensayo con el usuario de aplicación es independiente
y no cubre todas las operaciones de la suite bajo ese rol.

## Incidencias durante el trabajo

- Una primera prueba encontró la ruta física en la respuesta documental. Se eliminó del serializador y se repitió la prueba.
- Una ejecución inicial sobre PostgreSQL informó nueve errores de conexión. No se atribuyó una causa definitiva. Se corrigió el cierre de respuestas de archivo y se repitieron las suites con clústeres nuevos.
- La primera ejecución del script reutilizable en Windows quedó esperando la salida heredada de pg_ctl. Se interrumpió el ensayo, se comprobó la desaparición de su directorio temporal y se cambió la captura de salida para limitarla a psql.

## Límites del resultado

No se usaron datos de producción. Docker, Compose, Nginx, ClamAV y age no se ejecutaron
en conjunto. No se validaron certificados, permisos del host, imágenes Linux, Gunicorn activo,
PostgreSQL 16 de Compose, firmas del antivirus, programación de copias, restauración de media,
alertas externas ni ejecución remota del flujo de GitHub. La prueba de PostgreSQL 18.6 no
sustituye el ensayo en la versión 16. No se midió cobertura porcentual, carga real ni RPO/RTO.
El cambio de secretos y la migración de instalaciones existentes siguen pendientes.
