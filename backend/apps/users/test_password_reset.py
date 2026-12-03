import pytest
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache.backends.locmem import LocMemCache
from django.test import override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.users.models import User
from apps.users.services import (
    get_password_reset_email_token,
    store_password_reset_email_token,
)
from apps.users.tasks import send_password_changed_email, send_password_reset_email
from apps.users.throttles import (
    PasswordResetConfirmEmailThrottle,
    PasswordResetConfirmIPThrottle,
    PasswordResetRequestEmailThrottle,
    PasswordResetRequestIPThrottle,
)


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email="password-reset@example.com",
        username="password-reset-user",
        name="Password Reset",
        password="ExistingSafePassword!2026",
        is_active=True,
    )


@pytest.fixture
def client():
    return APIClient()


@pytest.mark.django_db
def test_request_returns_same_message_whether_user_exists_or_not(
    client, user, monkeypatch, django_capture_on_commit_callbacks
):
    queued_emails = []
    monkeypatch.setattr(
        "apps.users.views.send_password_reset_email.delay",
        lambda *args: queued_emails.append(args),
    )
    url = reverse("password-reset-request")

    with django_capture_on_commit_callbacks(execute=True):
        existing_response = client.post(url, {"email": user.email}, format="json")
    with django_capture_on_commit_callbacks(execute=True):
        missing_response = client.post(
            url, {"email": "missing-password-reset@example.com"}, format="json"
        )

    assert existing_response.status_code == missing_response.status_code == 200
    assert existing_response.data == missing_response.data
    assert len(queued_emails) == 1
    assert queued_emails[0][0] == user.email
    assert queued_emails[0][1]
    assert queued_emails[0][2]
    stored_token = get_password_reset_email_token(queued_emails[0][2])
    assert stored_token
    assert stored_token not in queued_emails[0]


@pytest.mark.django_db
def test_confirm_changes_password_keeps_tokens_valid_and_sends_notice(
    client, user, monkeypatch, django_capture_on_commit_callbacks
):
    refresh = RefreshToken.for_user(user)
    access_token = str(refresh.access_token)
    queued_notices = []
    monkeypatch.setattr(
        "apps.users.views.send_password_changed_email.delay",
        lambda *args: queued_notices.append(args),
    )
    token = default_token_generator.make_token(user)
    data = {
        "uid": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": token,
        "new_password": "NewSafePassword!2026",
    }

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(reverse("password-reset-confirm"), data, format="json")

    user.refresh_from_db()
    assert response.status_code == 200
    assert user.check_password(data["new_password"])
    assert response.data["detail"] == "Contraseña actualizada correctamente."
    assert not BlacklistedToken.objects.filter(token__jti=str(refresh["jti"])).exists()
    assert not default_token_generator.check_token(user, token)
    assert queued_notices == [(user.email,)]

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    assert client.get(reverse("profile")).status_code == 200

    refresh_response = client.post(
        reverse("token-refresh"), {"refresh": str(refresh)}, format="json"
    )
    assert refresh_response.status_code == 200
    assert refresh_response.data["access"]


@pytest.mark.django_db
def test_confirm_rejects_invalid_token_without_changing_password(client, user):
    response = client.post(
        reverse("password-reset-confirm"),
        {
            "uid": urlsafe_base64_encode(force_bytes(user.pk)),
            "token": "invalid-token",
            "new_password": "NewSafePassword!2026",
        },
        format="json",
    )

    user.refresh_from_db()
    assert response.status_code == 400
    assert not user.check_password("NewSafePassword!2026")
    assert user.check_password("ExistingSafePassword!2026")


@pytest.mark.django_db
def test_confirm_applies_django_password_validators(client, user):
    response = client.post(
        reverse("password-reset-confirm"),
        {
            "uid": urlsafe_base64_encode(force_bytes(user.pk)),
            "token": default_token_generator.make_token(user),
            "new_password": "123",
        },
        format="json",
    )

    assert response.status_code == 400
    assert "new_password" in response.data


@pytest.mark.django_db
@override_settings(
    FRONTEND_PASSWORD_RESET_URL="https://frontend.example/reset-password"
)
def test_reset_email_contains_https_frontend_link():
    token_reference = store_password_reset_email_token("reset-token")
    send_password_reset_email.run(
        "user@example.com", "encoded-user-id", token_reference
    )

    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["user@example.com"]
    assert (
        "https://frontend.example/reset-password?uid=encoded-user-id&token=reset-token"
        in mail.outbox[0].body
    )
    assert get_password_reset_email_token(token_reference) is None


@pytest.mark.django_db
def test_reset_email_rejects_non_https_frontend_url():
    token_reference = store_password_reset_email_token("reset-token")
    with (
        override_settings(
            FRONTEND_PASSWORD_RESET_URL="http://frontend.example/reset-password"
        ),
        pytest.raises(ValueError, match="must use HTTPS"),
    ):
        send_password_reset_email.run(
            "user@example.com", "encoded-user-id", token_reference
        )


@pytest.mark.django_db
def test_password_changed_email_contains_security_notice():
    send_password_changed_email.run("user@example.com")

    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["user@example.com"]
    assert "Si no fuiste tú" in mail.outbox[0].body


@pytest.mark.django_db
def test_request_is_rate_limited_by_ip_and_email(client, monkeypatch):
    request_rates = {
        **PasswordResetRequestIPThrottle.THROTTLE_RATES,
        "password_reset_request_ip": "1/hour",
        "password_reset_request_email": "1/hour",
    }
    monkeypatch.setattr(PasswordResetRequestIPThrottle, "THROTTLE_RATES", request_rates)
    monkeypatch.setattr(
        PasswordResetRequestEmailThrottle, "THROTTLE_RATES", request_rates
    )
    monkeypatch.setattr(
        PasswordResetRequestIPThrottle,
        "cache",
        LocMemCache("password-reset-ip-throttle-test", {}),
    )
    monkeypatch.setattr(
        PasswordResetRequestEmailThrottle,
        "cache",
        LocMemCache("password-reset-email-throttle-test", {}),
    )
    url = reverse("password-reset-request")

    first = client.post(
        url,
        {"email": "first-throttle@example.com"},
        format="json",
        REMOTE_ADDR="192.0.2.10",
    )
    email_limited = client.post(
        url,
        {"email": "first-throttle@example.com"},
        format="json",
        REMOTE_ADDR="192.0.2.11",
    )
    ip_limited = client.post(
        url,
        {"email": "second-throttle@example.com"},
        format="json",
        REMOTE_ADDR="192.0.2.10",
    )

    assert first.status_code == 200
    assert email_limited.status_code == 429
    assert ip_limited.status_code == 429


@pytest.mark.django_db
def test_confirm_is_rate_limited_by_ip_and_email(client, user, monkeypatch):
    confirm_rates = {
        **PasswordResetConfirmIPThrottle.THROTTLE_RATES,
        "password_reset_confirm_ip": "1/hour",
        "password_reset_confirm_email": "1/hour",
    }
    monkeypatch.setattr(PasswordResetConfirmIPThrottle, "THROTTLE_RATES", confirm_rates)
    monkeypatch.setattr(
        PasswordResetConfirmEmailThrottle, "THROTTLE_RATES", confirm_rates
    )
    monkeypatch.setattr(
        PasswordResetConfirmIPThrottle,
        "cache",
        LocMemCache("password-reset-confirm-ip-throttle-test", {}),
    )
    monkeypatch.setattr(
        PasswordResetConfirmEmailThrottle,
        "cache",
        LocMemCache("password-reset-confirm-email-throttle-test", {}),
    )
    other_user = User.objects.create_user(
        email="other-password-reset@example.com",
        username="other-password-reset-user",
        name="Other Password Reset",
        password="ExistingSafePassword!2026",
        is_active=True,
    )
    url = reverse("password-reset-confirm")
    first_uid = urlsafe_base64_encode(force_bytes(user.pk))
    first = client.post(
        url,
        {"uid": first_uid, "token": "invalid", "new_password": "Ignored123!"},
        format="json",
        REMOTE_ADDR="192.0.2.20",
    )
    email_limited = client.post(
        url,
        {"uid": first_uid, "token": "invalid", "new_password": "Ignored123!"},
        format="json",
        REMOTE_ADDR="192.0.2.21",
    )
    ip_limited = client.post(
        url,
        {
            "uid": urlsafe_base64_encode(force_bytes(other_user.pk)),
            "token": "invalid",
            "new_password": "Ignored123!",
        },
        format="json",
        REMOTE_ADDR="192.0.2.20",
    )

    assert first.status_code == 400
    assert email_limited.status_code == 429
    assert ip_limited.status_code == 429
