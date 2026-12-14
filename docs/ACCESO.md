# Acceso con usuario y contraseña

El cambio es permanente para todos los perfiles, incluidos los administradores. Se retiraron la dependencia django-otp, el alta por consola, la ruta de verificación, el formulario y el middleware del autenticador. Se conservan Axes, validadores, vencimiento por inactividad, caducidad de claves temporales y autorización por rol. El cambio de versión de sesión obliga a volver a ingresar. Los administradores conservan cookies de sesión incluso si marcan Recordarme.

La pérdida de la contraseña permite acceder sin comprobación adicional. Mantener las cuentas privilegiadas en una red privada con credenciales únicas. Esta actualización no autoriza el despliegue institucional.

## VM de prueba ya creada

Transferir y extraer la nueva distribución en una carpeta independiente. Conservar la carpeta anterior y el directorio temporal con secretos, certificados, medios y respaldos. Verificar una copia recuperable antes de actualizar. Desde la nueva raíz ejecutar con Docker Compose 2.24.4 o posterior y el identificador original de la VM de ensayo.

```bash
sudo bash tools/actualizar_qa.sh judicialqaa0f347d8a02f544a
```

El script comprueba que la base se llama judicialqa y que el host es localhost. Reconstruye web y migrador, comprueba migraciones sin aplicarlas, limita HTTPS a la VM, reaplica la matriz de permisos en una transacción y recrea el servicio web. El proxy y la web pueden interrumpirse unos instantes. No inicializa PostgreSQL ni reemplaza usuarios, credenciales, adjuntos o volúmenes. Conservar la nueva carpeta porque Nginx monta su configuración. Si los nombres cambiaron, consultar docker ps. No ejecutar prueba_docker.sh para actualizar una VM existente.

Ingresar desde Firefox en Kali por https://localhost/login/ con la contraseña existente. Si fue asignada por un administrador, sigue vigente el cambio obligatorio. El certificado de prueba original dura un día y no se renueva con este cambio.

## Datos anteriores y validación

En bases nuevas no se crea la tabla de dispositivos. En instalaciones anteriores queda inactiva y sin permisos para judicial_app. Se conserva lectura para judicial_respaldo y no se borran datos históricos. Para actualizar otro entorno, reconstruir web y migrador y ejecutar configurar_permisos con el migrador antes de verificar_rol. Descartar las antiguas configuraciones temporales de pausa al recrear la web.

Se verificaron 123 pruebas en PostgreSQL 16 temporal y 119 en SQLite, con cuatro omisiones por motor. El ensayo de compatibilidad simula la tabla anterior y su secuencia dentro de una transacción reversible. Se validó el ingreso directo en configuración de producción, la API, la caducidad de sesiones anteriores, el cierre y el rechazo de la antigua ruta. El script de la VM se comprobó sintácticamente. La ejecución Docker en Kali queda pendiente.
