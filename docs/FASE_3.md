# Fase 3. PostgreSQL e integridad de los expedientes

14 de diciembre de 2026. Trabajo sobre la revisión `94e1f79` y los cambios locales de la fase 2. Se conservaron esos cambios. No se accedió a bases institucionales, no se cambiaron credenciales reales y no se desplegaron contenedores.

## Permisos y separación de funciones

En la fase 1 se habían separado usuarios, pero el rol de ejecución recibía automáticamente permisos de escritura sobre todas las tablas nuevas. La nueva matriz utiliza **30 tablas explícitas** del esquema public, incluidas las de Django y sus extensiones. Al incorporar aplicaciones o tablas hay que actualizar y probar esta matriz. Los objetos futuros no heredan esos permisos.

| Identidad | Uso previsto |
|---|---|
| Administrador del clúster | Inicialización y tareas de DBA. No se suministra a la aplicación web. |
| judicial_migrador | Propietario de las tablas, migraciones y aplicación de permisos después de migrar. |
| judicial_app | Operaciones ordinarias por grupo de tablas. No puede crear tablas en public. |
| judicial_respaldo | SELECT sobre tablas y secuencias necesarias para pg_dump. En una instalación nueva se añade el valor predeterminado de transacciones de solo lectura. |

| Grupo de judicial_app | Acceso |
|---|---|
| Migraciones, permisos y tipos de contenido de Django | Lectura |
| Bitácora de Django, auditoría, historial de estados y versiones documentales | Lectura e inserción |
| Expedientes, cuentas y perfiles | Lectura, inserción y edición. Se impide el borrado físico. |
| Catálogos, sesiones y otros recursos operativos enumerados en la matriz | Lectura, inserción, edición y borrado |
| Secuencias de tablas con inserción autorizada | USAGE |

El administrador de Django desactiva el borrado de cuentas y registros de auditoría. Para dar de baja una cuenta se usa el estado inactivo. La consulta de expedientes por abogado continúa dependiendo de los permisos de Django. No se ha implementado seguridad por fila en PostgreSQL. La protección contra modificaciones históricas aplica al rol web. El propietario de las tablas y los administradores conservan capacidad de mantenimiento.

El servicio migrate ejecuta las migraciones y luego `configurar_permisos`. El comando comprueba al migrador y aplica las concesiones en una transacción independiente. El arranque de Gunicorn exige `verificar_rol` y migraciones al día. Se verifican identidad, pertenencias directas, atributos administrativos, creación de esquema y privilegios efectivos de tablas incluidas concesiones por columnas. La prueba no sustituye una auditoría de funciones privilegiadas, otras bases, extensiones, secuencias o esquemas ajenos al proyecto.

## Integridad y concurrencia

| Cambio | Efecto |
|---|---|
| `catalogos/migrations/0004_integridad_indices.py` | Índice funcional para búsquedas de partes y unicidad sin distinción de mayúsculas para juzgados y tipos dentro de su categoría. El resultado de UPPER depende de la intercalación de la base. |
| `procesos/migrations/0007_integridad_indices.py` | Controles de tamaño documental no negativo, estados permitidos y roles de parte. Añade cuatro índices para listados y fechas. |
| Bloqueos para partes | En PostgreSQL las búsquedas y altas mediante el servicio adquieren bloqueos transaccionales por nombre normalizado en orden estable. Los homónimos no se fusionan mediante una restricción global. Esta coordinación solo protege a los escritores que utilizan el mismo servicio. |
| Correlativos | Se exige una transacción abierta que abarque el bloqueo de categoría y la inserción. Se mantiene la unicidad de la fase 1. |

Las migraciones comprueban datos incompatibles antes de crear los objetos de cada migración. No corrigen ni renombran datos. El operador debe detener el despliegue y conciliar las diferencias con los responsables de la información. La comprobación previa no evita los bloqueos de las operaciones DDL.

## Consultas y conexiones

- La lista, panel, detalle y exportaciones recuperan relaciones de partes con sus nombres, ordenadas por clave primaria. Se conservó el criterio de primera parte de cada rol.
- El panel obtiene los cuatro indicadores de expedientes en una agregación. El contexto de notificaciones cuenta totales y urgencias en SQL y materializa como máximo diez tareas y diez eventos para seleccionar los diez primeros. Se intercambian dos consultas adicionales de agregado por una cota de objetos en memoria.
- La lista REST no carga el historial, tareas o archivos de cada fila. Los detalles precargan responsables y actuaciones. Las señales de auditoría evitan búsquedas separadas de los campos relacionados del estado anterior.
- Excel y el PDF general recorren el conjunto en lotes de 500. Excel usa escritura secuencial y conserva valores como texto. El resultado final de Excel y la tabla de ReportLab siguen ocupando memoria. No se ha medido la capacidad máxima de exportación.
- Producción utiliza un tiempo de conexión de 5 segundos y verificación de salud al reutilizar conexiones. DB_CONN_MAX_AGE admite de 0 a 300 segundos. Su valor predeterminado es 0 fuera de Compose y 60 para la web WSGI de Compose. Usar 0 con ASGI. No se instaló un pool externo.
- Para un clúster nuevo se definen límites del rol web de 60 segundos por sentencia, 5 segundos de espera de bloqueo y 60 segundos en una transacción inactiva. Medir el efecto sobre exportaciones y escaneo de documentos antes de aprobar estos valores. Las sesiones existentes deben renovarse para recoger cambios del rol.
- Fuera de Compose, DB_SSLMODE usa **verify-full**. Montar la CA apropiada mediante DB_SSLROOTCERT o el almacén de libpq y utilizar un nombre válido en el certificado. Compose configura **disable** en la red local de datos del mismo host. Ese tráfico no está cifrado. Si la institución exige TLS interno o la base se separa de host, preparar certificados, revisar pg_hba.conf y configurar también el cliente de respaldos. No se probó una conexión TLS real.

## Resultados de verificación

| Comprobación | Resultado |
|---|---|
| PostgreSQL 18.6 temporal, Python 3.14.4, Django 6.0.11 | 88 de 88 satisfactorias, incluidas 11 nuevas respecto a fase 2. El tiempo de la suite comunicado por Django fue de 17,104 segundos, sin contar la creación del clúster. |
| SQLite aislado | 84 satisfactorias, cuatro omitidas por requerir PostgreSQL. |
| Roles | El migrador aplicó dos veces la matriz. Se verificó el rol web, se abrió el panel, se creó un proceso y se comprobó su registro. |
| Escrituras denegadas | Cinco sentencias con judicial_app contra auditoría, historial, versiones, expedientes y migraciones. Una con judicial_respaldo contra categorías. Se usó WHERE false para que ninguna sentencia afectara filas incluso ante un fallo. |
| Copia | pg_dump con el lector, pg_restore sobre base vacía y comprobación de un registro sintético. No cubre documentos físicos ni cifrado de respaldos. |
| Evolución de esquema | En SQLite se detuvo la migración por nombres duplicados y por tamaño negativo. Se comprobó que conservaba los registros y, corregidos los datos sintéticos, se ensayó avance, reversión y nuevo avance. |
| Validación adicional | Sin cambios pendientes de generar, sintaxis Bash de entrypoint válida y YAML de Compose procesado. No se ejecutó Docker. |

La suite se ejecuta con una identidad de pruebas con capacidad de crear una base temporal. Las comprobaciones de roles se ejecutan por separado con credenciales efímeras. No se afirma que todas las pruebas se ejecutaran con judicial_app.

### Medición de carga de partes

Con 25 expedientes, dos partes por expediente y los mismos nombres devueltos, la lectura sin precarga necesitó **101 consultas**, frente a **2 con precarga**, en ambos motores. Es el segmento de consulta y acceso a las partes, no la página completa ni una medición de latencia.

### Planes PostgreSQL

Se generaron 10 000 expedientes, 10 000 tareas y 10 000 eventos sintéticos en la base desechable. Después de ANALYZE se ejecutó EXPLAIN con análisis y búferes sobre cuatro consultas de selección. Los resultados observados fueron:

| Consulta | Índice elegido con Index Scan | Filas devueltas |
|---|---|---:|
| Últimos expedientes actualizados | proc_actualizado_id | 25 |
| Actualizados por abogado | proc_abogado_actualizado | 25 |
| Tareas pendientes por fecha | accion_pendiente_fecha | 10 |
| Eventos desde hoy | evento_fecha_hora | 5 |

Las consultas de planes reproducen el filtrado y orden principal. La distribución real, las uniones, la versión y las estadísticas pueden cambiar el plan. No se midió una mejora porcentual de tiempos, consumo de disco o capacidad concurrente institucional.

## Procedimiento para una copia de ensayo

1. Confirmar que se trata de una **base dedicada**. El comando de permisos revoca permisos de los dos roles sobre tablas y secuencias del esquema public para volver a conceder la lista explícita. No usar en una base compartida.
2. Guardar copia verificada de la base, medios, propietarios y permisos vigentes. Ensayar la restauración. No utilizar datos identificables en desarrollo.
3. Para un volumen nuevo, el inicializador de Docker ejecuta deploy/roles.sql. Para un volumen existente no repetir el inicializador ni borrar el volumen. El DBA debe revisar titularidad de tablas y secuencias, permisos de CONNECT y del esquema, pertenencias, search_path y límites del rol web. Los ALTER ROLE del inicializador no se aplican solos a volúmenes existentes.
4. Programar una ventana con escrituras detenidas. Estimar el espacio de los nuevos índices y el bloqueo de las tablas. Revisar `python manage.py migrate --plan` con la identidad del migrador. Aplicar primero sobre una copia con PostgreSQL 16, versión declarada en Compose. Si existen incompatibilidades, detenerse y resolverlas de forma documentada.
5. En la copia, con el migrador ejecutar `python manage.py migrate --noinput` y después `python manage.py configurar_permisos`. En Compose la orden migrar_y_autorizar realiza ambos pasos. Si falla la segunda operación puede haberse confirmado la primera. No abrir el servicio hasta validar ambas.
6. Con la identidad web ejecutar `python manage.py verificar_rol` y `python manage.py migrate --check`. Ensayar autenticación, altas, ediciones, exportaciones y recuperación. Los comandos administrativos que modifican históricos, como normalizar_todo, requieren revisión del DBA y una identidad de mantenimiento autorizada.
7. Para volver atrás conservar las escrituras posteriores al corte. Ensayar la reversión de procesos a 0006 antes de catalogos a 0003, junto con la versión compatible de la aplicación y los permisos correspondientes. Revertir migraciones no revierte permisos ni ajustes de rol. No habilitar automáticamente los permisos amplios previos.

## Pruebas reproducibles

Con los requisitos de la fase 2, desde una terminal de pruebas:

```powershell
python manage.py test common procesos usuarios catalogos core_api --settings=gestion_procesos.test_settings
python manage.py makemigrations --dry-run --check --settings=gestion_procesos.test_settings
python tools/pruebas_pg.py "C:\Program Files\PostgreSQL\18\bin"
```

El último comando crea su propio clúster temporal en loopback. No recibe parámetros de bases externas. En la estación de auditoría se utilizó el entorno aislado documentado en [fase 1](RESULTADOS_FASE_1.md).

## Archivos afectados

- Roles y despliegue: `deploy/roles.sql`, `common/permisos_pg.py`, `common/management/commands/configurar_permisos.py`, `common/management/commands/verificar_rol.py`, `usuarios/admin.py`, `entrypoint.sh`, `docker-compose.yml`, `.env.example`, `gestion_procesos/config/production.py`.
- Modelado y concurrencia: `catalogos/models.py`, `catalogos/utils.py`, `procesos/models.py`, `procesos/services/integridad.py` y las dos migraciones descritas anteriormente.
- Consultas y validación: `procesos/views.py`, `procesos/context_processors.py`, `procesos/signals.py`, `core_api/serializers.py`, `core_api/viewsets.py`, `templates/procesos/{dashboard,detalle,listado}.html`.
- Pruebas y documentación: `procesos/test_postgresql.py`, `common/test_configuracion.py`, `tools/pruebas_pg.py`, `README.md` y este informe.

## Referencias técnicas

[Privilegios PostgreSQL 16](https://www.postgresql.org/docs/16/ddl-priv.html) · [Privilegios predeterminados](https://www.postgresql.org/docs/16/sql-alterdefaultprivileges.html) · [Bloqueos PostgreSQL](https://www.postgresql.org/docs/16/explicit-locking.html) · [Interpretación de EXPLAIN](https://www.postgresql.org/docs/16/using-explain.html) · [Conexiones Django 6](https://docs.djangoproject.com/en/6.0/ref/databases/).
