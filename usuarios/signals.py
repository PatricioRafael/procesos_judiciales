from time import time

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from usuarios.auditoria import registrar
from usuarios.middleware import get_client_ip, get_current_request
from usuarios.models import EstadoAcceso, Perfil, RegistroAuditoria
from usuarios.acceso import requiere_otp, revocar


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def crear_perfil(sender, instance, created, **kwargs):
    if created and not instance.is_superuser:
        Perfil.objects.get_or_create(usuario=instance)


@receiver(user_logged_in)
def registrar_login(sender, request, user, **kwargs):
    accion = "Primer factor aceptado" if requiere_otp(user) else "Inicio de sesión"
    if request is not None:
        estado, _ = EstadoAcceso.objects.get_or_create(usuario=user)
        if estado.clave_temporal_hasta:
            accion = "Credencial temporal aceptada"
        request.session["revision_acceso"] = str(estado.revision)
        request.session["inicio_acceso"] = int(time())
        if requiere_otp(user):
            request.session.set_expiry(0)
    if request is not None and settings.SESSION_IDLE_TIMEOUT:
        request.session["ultima_actividad"] = int(time())
    RegistroAuditoria.objects.create(
        usuario=user, usuario_texto=user.username, accion=accion,
        modulo="Login Global", ip_address=get_client_ip(request), estado=RegistroAuditoria.Estado.EXITO,
    )


@receiver(user_logged_out)
def registrar_logout(sender, request, user, **kwargs):
    if user:
        RegistroAuditoria.objects.create(
            usuario=user, usuario_texto=user.username, accion="Cierre de sesión",
            modulo="Login Global", ip_address=get_client_ip(request), estado=RegistroAuditoria.Estado.EXITO,
        )


@receiver(user_login_failed)
def registrar_login_fallido(sender, credentials, request=None, **kwargs):
    request = request or get_current_request()
    RegistroAuditoria.objects.create(
        usuario=None, usuario_texto=str(credentials.get("username") or "desconocido")[:150],
        accion="Acceso fallido", modulo="Login Global",
        ip_address=get_client_ip(request), estado=RegistroAuditoria.Estado.FALLO,
    )


@receiver(post_save, sender=Perfil)
def auditar_cambio_rol(sender, instance, created, **kwargs):
    if not created:
        revocar(instance.usuario_id)
    accion = "Usuario creado" if created else "Cambio Privilegios"
    registrar(accion, modulo="User Management", detalle={
        "usuario": instance.usuario.username, "rol": instance.get_rol_display(),
    })

@receiver(pre_save, sender=settings.AUTH_USER_MODEL)
def detectar_cambio(sender, instance, update_fields, raw, **kwargs):
    instance._cambios_acceso = set()
    campos = {"is_active", "is_superuser", "is_staff", "password", "username"}
    if update_fields is not None:
        campos.intersection_update(update_fields)
    if raw or not instance.pk or not campos:
        return
    anterior = sender.objects.filter(pk=instance.pk).values(*campos).first()
    if anterior:
        instance._cambios_acceso = {k for k, v in anterior.items() if getattr(instance, k) != v}


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def cambio_acceso(sender, instance, created, raw, **kwargs):
    if raw:
        return
    request = get_current_request()
    actor = getattr(request, "user", None)
    cambios = getattr(instance, "_cambios_acceso", set())
    # Incluye altas y restablecimientos desde el panel técnico de Django.
    temporal = bool(actor and actor.is_superuser and actor.pk != instance.pk
                    and (created or "password" in cambios) and instance.has_usable_password())
    if cambios or temporal:
        revocar(instance.pk, temporal=temporal)
        registrar("Credencial temporal emitida" if temporal else "Acceso actualizado",
                  "User Management", {"usuario_id": instance.pk, "campos": sorted(cambios)})
