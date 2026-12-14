# Fase 6 · Pruebas y calidad del software

> Nota histórica. Las pruebas anteriores de segundo factor corresponden a una versión retirada. Rige el [acceso con contraseña](ACCESO.md).

14 de diciembre de 2026. **NO APTO PARA PRODUCCIÓN.** La suite local aporta evidencia sobre Django y la base de datos. Continúan pendientes la ejecución de CI en Linux, Docker, las pruebas de aceptación y la continuidad operativa.

## Resultados reproducibles

Entorno local Windows, Python 3.14, Django 6.0.11, Coverage.py 7.18.0 y Ruff 0.17.7. Se utilizó gestion_procesos.test_settings y almacenamiento temporal. No se operó sobre cuentas, adjuntos ni bases institucionales.

| Ejecución | Pruebas aprobadas | Omitidas | Sentencias | Ramas | Combinada |
| --- | ---: | ---: | ---: | ---: | ---: |
| SQLite inicial | 96 | 4 | 2173/2866 | Sin desglose registrado | 71 % redondeado |
| SQLite final | 112 | 4 | 2412/2856 (84,45 %) | 411/622 (66,08 %) | 81,17 % |
| PostgreSQL 18 temporal | 116 | 0 | 2459/2856 (86,10 %) | 429/622 (68,97 %) | 83,04 % |

La cobertura combinada divide sentencias y salidas de decisión cubiertas por el total de ambas. Las mediciones son independientes. PostgreSQL incluye la preparación del clúster, aplicación y comprobación de permisos y restauración de un registro sintético. Se comprobaron seis denegaciones de escritura. SQLite omite pruebas específicas del motor. La medición inicial precede a la refactorización, por lo que cambió el denominador.

Se incluyen catalogos, common, core_api, gestion_procesos, procesos y usuarios. Se omiten migraciones, tests.py y test_*.py, incluido test_settings. No mide plantillas, JavaScript, herramientas externas ni contenedores. Los informes HTML locales están en .venv/fase6/html-sqlite e .venv/fase6/html-pg, fuera de Git. Contienen código fuente y deben permanecer privados.

## Cambios y evidencia

| Archivos | Problema, solución y alcance |
| --- | --- |
| catalogos/forms.py, catalogos/views.py | El formulario consultaba una categoría sin validar y las vistas indexaban directamente nombres de catálogo desconocidos. Se usa la categoría validada y una función común devuelve 404 ante catálogos inexistentes. |
| catalogos/management/commands/normalizar_todo.py | Se unifica el cálculo de campos modificados de contratos, observaciones, tareas, eventos y documentos. Se mantiene la transacción y se recorren textos con iterator. El ensayo usa datos sintéticos. No ejecutar este comando en producción sin revisión de homónimos, históricos y permisos de escritura. |
| catalogos/test_calidad.py | Ocho pruebas de alta, edición, duplicados, permisos, entradas inválidas, semilla, reclasificación, simulación, idempotencia y reversión transaccional. |
| common/test_alta_totp.py | Tres pruebas de terminal, rol, dispositivo duplicado, alta y reversión. Se simulan la terminal y el resultado del verificador. Los ensayos previos de acceso generan códigos TOTP. |
| procesos/descargas.py, procesos/views.py, core_api/viewsets.py | Una sola implementación de descarga tras autorizar en cada canal. Cierra el archivo si falla la auditoría y transfiere el cierre a FileResponse en caso de éxito. Se preservan las respuestas específicas ante archivos ausentes o inaccesibles. Se extrae la carga por lotes. Tres capturas generales documentadas preservan la respuesta JSON, el lote parcial o el mensaje de reemplazo y registran un error sin datos del archivo. |
| procesos/models.py, procesos/services/pdf_service.py | Se delimitan fallos esperados al leer tamaño y se separa la comprobación estructural de PDF de los controles previos. |
| procesos/test_seguridad.py | Cinco pruebas de descarga autorizada web y REST, errores de almacenamiento, cierre tras fallo de auditoría, carga mixta y exceso de adjuntos. |
| gestion_procesos/config/development.py, gestion_procesos/config/production.py, gestion_procesos/test_settings.py, usuarios/apps.py, usuarios/tests.py | Se explicitan importaciones usadas en ajustes, se documenta el registro de señales y se retira una variable sin uso. |
| pyproject.toml, requirements-quality.txt, tools/revisar_funciones.py, .github/workflows/calidad.yml | Reglas de análisis, dependencias exclusivas de pruebas, inventario de funciones y controles de integración continua. |

## Controles de calidad

- **CUMPLE** para las reglas Ruff E4, E7, E9, F, C901 y BLE001 configuradas. Se redujeron tres funciones con complejidad superior a diez. No se certifica todo el estilo ni la ausencia de código muerto. Django no encontró incidencias ni migraciones pendientes de generar. Las tres pruebas locales del modelo Compose pasaron.
- **CUMPLE PARCIALMENTE** en cobertura. Se eligieron mínimos de 75 % combinado para SQLite y 80 % para PostgreSQL. Son decisiones iniciales del proyecto, no estándares institucionales. Las ramas siguen por debajo del 70 %. Priorizar procesos/views.py (52 salidas sin cubrir), usuarios/views.py (26), procesos/services/pdf_service.py (18) y core_api/viewsets.py (16). Añadir casos de exportación, filtros de auditoría y errores de archivos.
- **CUMPLE PARCIALMENTE** en mantenibilidad. El recorrido AST no encontró cuerpos completos idénticos de funciones de al menos ocho líneas en las seis aplicaciones. No detecta fragmentos parciales ni equivalencias con nombres distintos. Superan 60 líneas create en core_api/viewsets.py (84), exportar_proceso_pdf (75), _construir_linea_tiempo (71) y get_context_data (63) en procesos/views.py y procesar_y_guardar_pdf en procesos/services/pdf_service.py (65).
- **NO VERIFICADO** en GitHub Actions. Se procesó localmente el YAML del flujo de cinco pasos. La ejecución remota prevista usa Ubuntu 24.04, Python 3.12 y PostgreSQL 16. Faltan pruebas de navegador, carga, ClamAV real, HTTPS y recuperación integral. El éxito en PostgreSQL 18 local no valida esas condiciones.

## Cómo repetir las comprobaciones

Usar un entorno virtual exclusivo de pruebas con dependencias de requirements.txt y requirements-quality.txt. En Linux amd64 con CPython 3.12 el flujo instala deploy/requirements.lock con hashes. Ejecutar desde la raíz como usuario sin privilegios. El programa de PostgreSQL crea y detiene su propio clúster temporal. No proporcionar una URL de base real.

```bash
export DJANGO_SETTINGS_MODULE=gestion_procesos.test_settings
ruff check catalogos common core_api gestion_procesos procesos usuarios tools manage.py
python tools/revisar_funciones.py
python manage.py check
python manage.py makemigrations --check --dry-run
python tools/validar_compose.py
export COVERAGE_FILE=.coverage.sqlite
python -m coverage run manage.py test common procesos usuarios catalogos core_api
python -m coverage report
python -m coverage html -d htmlcov/sqlite
export COVERAGE_FILE=.coverage.pg
python -m coverage run tools/pruebas_pg.py /usr/lib/postgresql/16/bin
python -m coverage report --fail-under=80
python -m coverage html -d htmlcov/pg
```
