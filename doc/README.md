# Proyecto

Monorepo: Flutter (mobile) + Django REST Framework (backend) + Celery + PostGIS + Redis.

## Estructura
 `mobile/`    App Flutter
 `backend/`   API Django, Admin y tareas Celery
 `contracts/` Contrato OpenAPI
 `infra/`     CloudFormation
 `.github/`   CI/CD

## Puesta en marcha
Copia `.env.example` a `.env` en la raíz del repositorio y cambia, como mínimo,
`SECRET_KEY` y `POSTGRES_PASSWORD` por valores propios.

### Backend con Docker
Desde la raíz del repositorio:

```sh
docker compose --env-file .env -f backend/docker-compose.yml up --build
```

El servidor backend queda disponible en `http://localhost:8080`. Para detener los servicios,
usa `Ctrl+C`. Para eliminar también los datos locales, ejecuta:

```sh
docker compose --env-file .env -f backend/docker-compose.yml down -v
```

## Documentación de la API

Con el backend en marcha, abre estas direcciones en el navegador:

- Swagger UI: `http://localhost:8080/api/docs/`
- Esquema OpenAPI: `http://localhost:8080/api/schema/`
- ReDoc: `http://localhost:8080/api/redoc/`

Swagger UI permite consultar las rutas, métodos HTTP, datos de entrada, respuestas y errores.
También permite ejecutar las llamadas desde el navegador. El esquema OpenAPI se puede usar
con otras herramientas compatibles para generar clientes o compartir el contrato con frontend.

