from celery import shared_task
from django.core.mail import send_mail

from .services import CODE_TTL_SECONDS


@shared_task
def send_verification_email(email, code):
    send_mail(
        "Verifica tu correo.",
        f"Tu código es {code}. Tiempo restante {CODE_TTL_SECONDS // 60} minutos.",
        None,
        [email],
    )
