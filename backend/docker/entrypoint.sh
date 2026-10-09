#!/bin/sh
set -eu

# Celery and the web service share this image; only the web service migrates.
if [ "${1:-}" != "celery" ]; then
    python manage.py migrate --noinput
fi

exec "$@"
