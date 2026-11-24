from urllib.parse import urlencode

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

from .services import (
    CODE_TTL_SECONDS,
    delete_password_reset_email_token,
    get_password_reset_email_token,
)


@shared_task
def send_verification_email(email, code):
    send_mail(
        "Verifica tu correo.",
        f"Tu código es {code}. Tiempo restante {CODE_TTL_SECONDS // 60} minutos.",
        None,
        [email],
    )


@shared_task
def send_password_reset_email(email, uid, token_reference):
    token = get_password_reset_email_token(token_reference)
    if token is None:
        return

    frontend_url = settings.FRONTEND_PASSWORD_RESET_URL
    if not frontend_url.startswith("https://"):
        raise ValueError("FRONTEND_PASSWORD_RESET_URL must use HTTPS.")

    reset_url = f"{frontend_url}?{urlencode({'uid': uid, 'token': token})}"
    send_mail(
        "Restablece tu contraseña de WayGo",
        "Hemos recibido una solicitud para cambiar la contraseña de tu cuenta.\n\n"
        f"Para continuar, abre este enlace: {reset_url}\n\n"
        "Si no solicitaste este cambio, ignora este correo.",
        None,
        [email],
    )
    delete_password_reset_email_token(token_reference)


@shared_task
def send_password_changed_email(email):
    send_mail(
        "Tu contraseña de WayGo ha cambiado",
        "La contraseña de tu cuenta de WayGo se ha cambiado correctamente.\n\n"
        "Si no fuiste tú, ponte en contacto con el equipo de soporte.",
        None,
        [email],
    )
