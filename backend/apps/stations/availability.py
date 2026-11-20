import firebase_admin
from celery import shared_task
from django.conf import settings
from django.utils import timezone
from firebase_admin import credentials, messaging

from apps.users.models import FirebaseInstallation

from .models import AvailabilityAlert


def _firebase_app():
    try:
        return firebase_admin.get_app()
    except ValueError:
        credential_path = settings.FIREBASE_CREDENTIALS
        credential = (
            credentials.Certificate(credential_path) if credential_path else None
        )
        return firebase_admin.initialize_app(credential)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def notify_available_point(self, kind, point_id):
    alerts = AvailabilityAlert.objects.filter(
        kind=kind, point_id=point_id, active=True
    ).select_related("user", "point")
    for alert in alerts:
        installations = list(FirebaseInstallation.objects.filter(user=alert.user))
        if not installations:
            continue

        if kind == AvailabilityAlert.Kind.BIKE:
            title, body = _bike_copy(alert.user.language, alert.point.name)
        else:
            title, body = _charging_copy(alert.user.language, alert.point.name)

        app = _firebase_app()
        delivered = False
        for installation in installations:
            message = messaging.Message(
                notification=messaging.Notification(title=title, body=body),
                data={
                    "alert_id": str(alert.pk),
                    "kind": kind,
                    "point_id": point_id,
                },
                fid=installation.fid,
            )
            try:
                messaging.send(message, app=app)
                delivered = True
            except messaging.UnregisteredError:
                installation.delete()

        if delivered:
            alert.active = False
            alert.notified_at = timezone.now()
            alert.save(update_fields=["active", "notified_at"])


def _bike_copy(language, name):
    messages = {
        "ca": ("Ja hi ha bicicletes", f"Hi ha bicicletes disponibles a {name}."),
        "es": ("Ya hay bicicletas", f"Hay bicicletas disponibles en {name}."),
        "en": ("Bikes are available", f"Bikes are available at {name}."),
    }
    return messages.get(language, messages["ca"])


def _charging_copy(language, name):
    messages = {
        "ca": ("Carregador disponible", f"Hi ha un carregador disponible a {name}."),
        "es": ("Cargador disponible", f"Hay un cargador disponible en {name}."),
        "en": ("Charger available", f"A charger is available at {name}."),
    }
    return messages.get(language, messages["ca"])
