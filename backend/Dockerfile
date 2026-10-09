FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /usr/src/app

# Dependències del sistema
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 libsnappy1v5 \
        build-essential libpq-dev libsnappy-dev \
        gdal-bin libgdal-dev libgeos-dev libproj-dev \
    && rm -rf /var/lib/apt/lists/*

# Dependències Python (aprofita la cache de Docker)
COPY requirements/ requirements/
ARG REQUIREMENTS=prod
RUN pip install --upgrade pip && pip install -r requirements/${REQUIREMENTS}.txt

# Usuari sense privilegis
RUN useradd --create-home appuser

# Codi de l'aplicació
COPY --chown=appuser:appuser . .

# Entrypoint executable i carpetes escrivibles
RUN chmod +x ./docker/entrypoint.sh \
    && mkdir -p /usr/src/app/media /usr/src/app/staticfiles \
    && chown -R appuser:appuser /usr/src/app/media /usr/src/app/staticfiles

USER appuser

EXPOSE 8080
ENTRYPOINT ["./docker/entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8080"]
