"""Registra en la bitácora los inicios/cierres de sesión y los intentos fallidos."""
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .services import registrar_auditoria


@receiver(user_logged_in)
def al_iniciar_sesion(sender, request, user, **kwargs):
    registrar_auditoria(user, 'LOGIN', 'Sesión', user.pk, 'Inicio de sesión', request)


@receiver(user_logged_out)
def al_cerrar_sesion(sender, request, user, **kwargs):
    if user is not None:
        registrar_auditoria(user, 'LOGOUT', 'Sesión', user.pk, 'Cierre de sesión', request)


@receiver(user_login_failed)
def al_fallar_login(sender, credentials, request=None, **kwargs):
    intento = credentials.get('username', '')
    registrar_auditoria(None, 'LOGIN_FALLIDO', 'Sesión', '', f'Intento con usuario/correo: {intento}', request)
