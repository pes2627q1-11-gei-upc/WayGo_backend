import secrets

from django.core.cache import cache

CODE_TTL_SECONDS = 10 * 60
MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60


def _code_key(email):
    return f"email_verification:code:{email}"


def _attempts_key(email):
    return f"email_verification:attempts:{email}"


def _resend_key(email):
    return f"email_verification:resend:{email}"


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
