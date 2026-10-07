#!/usr/bin/env bash
# Crea el esqueleto del monorepo. Ejecútalo desde la raíz de tu repo clonado.
set -e

# Carpetas (con .gitkeep para que Git las suba aunque estén vacías)
DIRS=(
  "mobile"
  "backend/config/settings"
  "backend/apps"
  "backend/integrations/open_data"
  "backend/requirements"
  "contracts"
  "infra/cloudformation"
  ".github/workflows"
)
for d in "${DIRS[@]}"; do
  mkdir -p "$d"
  touch "$d/.gitkeep"
done

# Integraciones externas (un archivo por servicio)
for f in google_auth openai_moderation push; do
  touch "backend/integrations/$f.py"
done
for f in reve bicing ambici opendata; do
  touch "backend/integrations/open_data/$f.py"
done
touch backend/integrations/__init__.py backend/integrations/open_data/__init__.py

# Requirements
cat > backend/requirements/base.txt <<'EOF'
Django>=5.0
djangorestframework
drf-spectacular
djangorestframework-simplejwt
django-environ
psycopg[binary]
celery[redis]
django-celery-beat
redis
boto3
google-auth
requests
gunicorn
EOF
echo "-r base.txt
pytest
pytest-django
ruff" > backend/requirements/dev.txt
echo "-r base.txt" > backend/requirements/prod.txt

# Variables de entorno de ejemplo
cat > .env.example <<'EOF'
DJANGO_SETTINGS_MODULE=config.settings.dev
SECRET_KEY=cambia-esto
DEBUG=True
DATABASE_URL=postgis://postgres:postgres@db:5432/app
REDIS_URL=redis://redis:6379
CELERY_BROKER_URL=redis://redis:6379/0
CACHE_URL=redis://redis:6379/1
GOOGLE_CLIENT_ID=
OPENAI_API_KEY=
AWS_STORAGE_BUCKET_NAME=
FIREBASE_CREDENTIALS=
EOF

# .gitignore
cat > .gitignore <<'EOF'
# Secretos
.env
*.pem
firebase-*.json

# Python / Django
__pycache__/
*.pyc
.venv/
venv/
staticfiles/
db.sqlite3
.pytest_cache/
.ruff_cache/

# Flutter
mobile/.dart_tool/
mobile/build/
mobile/.flutter-plugins*
mobile/.packages
mobile/android/local.properties
mobile/ios/Pods/

# IDE / SO
.idea/
.vscode/
.DS_Store
EOF

# README
cat > README.md <<'EOF'
# Proyecto

Monorepo: Flutter (mobile) + Django REST Framework (backend) + Celery + PostGIS + Redis.

## Estructura
- `mobile/`    App Flutter
- `backend/`   API Django, Admin y tareas Celery
- `contracts/` Contrato OpenAPI
- `infra/`     CloudFormation
- `.github/`   CI/CD

## Puesta en marcha
Copia `.env.example` a `.env` y completa los valores.
EOF

echo "Estructura creada."
