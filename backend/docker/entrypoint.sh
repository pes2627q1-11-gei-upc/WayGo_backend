#!/bin/sh
set -eu

# Celery and the web service share this image; only the web service migrates and queues startup tasks.
if [ "${1:-}" != "celery" ]; then
    python manage.py migrate --noinput
    python manage.py sync_static_data
fi

exec "$@"