# Fase 5 · Autenticación y autorización institucional

14 de diciembre de 2026. Implementación probada con datos sintéticos. **NO APTO PARA PRODUCCIÓN** hasta completar los controles operativos y de infraestructura.

## Acceso efectivo

| Operación | Abogado activo | Administrador jurídico activo | Superusuario activo |
| --- | --- | --- | --- |
| Expedientes | Asignados | General | General |
| Gestión de catálogos | Sin escritura | Sí | Sí |
| Usuarios, auditoría y exportación de auditoría | No | No | Sí |
| Panel técnico de Django | No | No | Solo con staff |
| Cambio de contraseña propia | Sí | Sí | Sí |
| TOTP en producción | Si conserva staff | Obligatorio | Obligatorio |

Se conservan las restricciones por operación de procesos/acceso.py, catalogos/views.py y core_api/permissions.py. La API usa la sesión de Django y devuelve 403 durante la verificación pendiente y el cambio obligatorio.

**Cambio que requiere validación institucional.** Se reserva /admin/ al superusuario con staff. Los administradores jurídicos que entraban allí utilizarán las pantallas institucionales de procesos y catálogos. No se modificaron las cuentas existentes. Inventariar grupos, permisos directos, staff residual y superusuarios. No se verificó la equivalencia de todos los flujos manuales del panel anterior.

## Archivos y controles

| Archivos | Cambio y motivo |
| --- | --- |
| usuarios/models.py, usuarios/migrations/0004_estado_acceso.py, common/permisos_pg.py | Una revisión UUID por cuenta y vencimiento opcional permiten revocar sesiones sin recorrer la tabla de sesiones. El rol web recibe SELECT, INSERT y UPDATE. El respaldo conserva lectura. |
| usuarios/acceso.py, usuarios/signals.py | Cambiar usuario, contraseña, activación, staff, condición de superusuario o guardar un perfil renueva la revisión. Auditoría distingue primer factor, credencial temporal, ingreso ordinario y cambios administrativos. Se registran nombres de campos sin valores de contraseña. |
| usuarios/middleware.py, procesos/context_processors.py | Se comprueban perfil, revisión, vencimiento y TOTP antes de autorizar. Se omiten consultas de notificaciones en sesiones parciales. Hay cinco minutos para completar el segundo factor. Los administradores con TOTP reciben una cookie de sesión incluso si marcan Recordarme. |
| usuarios/admin.py, usuarios/views.py | El rol jurídico deja de conceder staff. Se protege la cuenta propia contra desactivación. El panel técnico protege los indicadores de privilegios propios. Se bloquea la fila de usuario al modificar, alternar y restablecer. |
| usuarios/forms.py, gestion_procesos/urls.py, templates/base.html, templates/registration/cambiar_clave.html | Cambio en /cambiar-clave/ con contraseña actual, nueva y confirmación. Se aplican validadores y se rechaza reutilizar la clave actual. |
| templates/registration/login.html, templates/usuarios/resetear_password.html | Indicaciones de recuperación asistida, entrega privada y caducidad. |
| usuarios/test_acceso.py | Diez pruebas adicionales de integración. |

La revocación se comprueba en la siguiente petición autenticada. No cancela peticiones en curso ni borra físicamente todas las sesiones. Los cambios SQL o mediante QuerySet.update omiten las señales del modelo. Utilizar las operaciones de aplicación y prever revocación explícita para procedimientos externos. Los cambios de grupos o permisos directos no renuevan por sí solos la revisión.

## Alta y recuperación asistida

1. Verificar identidad según el procedimiento institucional y registrar la solicitud sin incluir credenciales. No se habilitaron enlaces públicos de recuperación por correo.
2. Un superusuario crea la cuenta o restablece la contraseña desde Usuarios. Entregar una clave aleatoria exclusiva por un canal privado. Las contraseñas asignadas a terceros por el administrador web vencen a las 24 horas. Las existentes conservan su estado.
3. El usuario ingresa, completa TOTP cuando corresponda y sustituye la clave antes de consultar expedientes. La clave temporal puede volver a presentarse hasta el cambio o vencimiento. Si vence, emitir otra. El restablecimiento conserva TOTP. El alta presencial sigue la fase 1.
4. El cambio cierra la sesión e invalida las anteriores. Ante posible compromiso, desactivar la cuenta, revisar registros y gestionar el dispositivo. No se implementó recuperación automática por pérdida del segundo factor.

Los plazos de 24 horas y cinco minutos y el procedimiento de entrega requieren ratificación institucional. Se mantienen los doce caracteres mínimos y el bloqueo de Axes. Referencias de [autenticación de Django](https://docs.djangoproject.com/en/6.0/topics/auth/default/) y [gestión de sesiones de OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

## Actualización y reversión

1. Verificar respaldo restaurable y acceso técnico con autenticador en un entorno aislado. Avisar del cierre de sesiones antiguas. Evitar servir versiones con políticas distintas simultáneamente.
2. En ventana autorizada, aplicar la migración 0004 con el migrador, ejecutar configurar_permisos y comprobar verificar_rol con el usuario web. Compose contempla estos pasos. No iniciar la web nueva antes de disponer de tabla y permisos.
3. Validar un usuario por rol, bloqueo de API, acceso a expedientes, cambio obligatorio, revocación y auditoría. Las sesiones sin revisión deberán volver a autenticarse.
4. Si falla, suspender accesos. La versión anterior desconoce el vencimiento temporal. Antes de revertir, bloquear cuentas con claves temporales, invalidar sesiones y comprobar la matriz PostgreSQL anterior sobre una copia. Preservar los estados de acceso para recuperación.

## Resultados

- SQLite temporal con gestion_procesos.test_settings. 100 pruebas, 96 aprobadas y 4 de PostgreSQL omitidas.
- PostgreSQL 18 temporal mediante tools/pruebas_pg.py. 100 aprobadas. Se probaron migración, permisos idempotentes, seis escrituras denegadas y restauración de un registro sintético.
- Las pruebas nuevas cubren recuperación, vencimiento, reactivación, cambio de rol, separación de paneles, autodesactivación, caducidad TOTP, CSRF y cierre, orden de TOTP y cambio obligatorio, y cierre de sesiones simultáneas.
- Django system check sin incidencias. makemigrations --check --dry-run sin cambios pendientes. No se midió cobertura.
- No se modificaron cuentas reales ni se migraron bases institucionales. Pendientes PostgreSQL 16 en Docker, navegador y proxy reales, validación humana de recuperación y aceptación de la matriz.
