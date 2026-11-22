import re
import secrets

from django.core.cache import cache

from apps.users.models import User

CODE_TTL_SECONDS = 10 * 60
PASSWORD_RESET_EMAIL_TOKEN_TTL_SECONDS = 3 * 24 * 60 * 60
MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60


def _code_key(email):
    return f"email_verification:code:{email}"


def _attempts_key(email):
    return f"email_verification:attempts:{email}"


def _resend_key(email):
    return f"email_verification:resend:{email}"


def _password_reset_email_token_key(reference):
    return f"password_reset_email:token:{reference}"


def store_password_reset_email_token(token):
    reference = secrets.token_urlsafe(32)
    cache.set(
        _password_reset_email_token_key(reference),
        token,
        PASSWORD_RESET_EMAIL_TOKEN_TTL_SECONDS,
    )
    return reference


def get_password_reset_email_token(reference):
    return cache.get(_password_reset_email_token_key(reference))


def delete_password_reset_email_token(reference):
    cache.delete(_password_reset_email_token_key(reference))


def create_verification_code(email):
    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(_code_key(email), code, CODE_TTL_SECONDS)
    cache.set(_attempts_key(email), 0, CODE_TTL_SECONDS)
    return code


def check_verification_code(email, code):
    cached_code = cache.get(_code_key(email))
    if cached_code is None:
        return False

    if secrets.compare_digest(code, cached_code):
        cache.delete(_code_key(email))
        cache.delete(_attempts_key(email))
        return True

    try:
        attempts = cache.incr(_attempts_key(email))
    except ValueError:
        return False
    if attempts >= MAX_ATTEMPTS:
        cache.delete(_code_key(email))
        cache.delete(_attempts_key(email))
    return False


def get_remaining_attempts(email):
    attempts = cache.get(_attempts_key(email))
    if attempts is None:
        return 0
    return MAX_ATTEMPTS - attempts


def start_resend_cooldown(email):
    return cache.add(_resend_key(email), 1, RESEND_COOLDOWN_SECONDS)


def _generate_unique_username(email):
    base = re.sub(r"[^a-zA-Z0-9._]", "", email.split("@")[0])[:40] or "usuario"
    username = base
    suffix = 1
    while User.objects.filter(username__iexact=username).exists():
        username = f"{base}{suffix}"
        suffix += 1
    return username


def get_or_create_google_user(google_data):
    email = google_data["email"]

    user = User.objects.filter(email__iexact=email).first()

    if user is None:
        user = User.objects.create_user(
            email=email,
            username=_generate_unique_username(email),
            name=google_data["name"] or email.split("@")[0],
            is_active=True,
        )
        return (user, True)

    if not user.is_active:
        user.is_active = True
        user.set_unusable_password()
        user.save()
    return (user, False)
