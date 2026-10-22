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

### Probar una sesión de invitado

1. En Swagger, abre `POST /api/auth/guest-session/` y pulsa **Try it out** y **Execute**.
   No necesita cuerpo ni token. La respuesta `201` incluye el token en `access`.
2. Pulsa **Authorize** y pega el valor de `access` (solo el token, sin escribir `Bearer `).
   Swagger añade el prefijo Bearer al enviar las llamadas protegidas.
3. Ejecuta `GET /api/auth/me/`. La respuesta debe indicar `is_guest: true`.
4. Un invitado no tiene perfil registrado: `GET /api/auth/profile/` y sus operaciones de
   edición responden `403 Forbidden`.

### Consultar y editar un perfil registrado

Para estas llamadas hace falta un JWT de un usuario registrado. Pulsa **Authorize** y pega
el token como se describe arriba. Después:

- `GET /api/auth/profile/` consulta el perfil del usuario autenticado.
- `PATCH /api/auth/profile/` cambia solo los campos enviados. Los campos editables son
  `email`, `username`, `name` y `language`.
- `PUT /api/auth/profile/` reemplaza los datos editables del perfil. Incluye los campos
  requeridos que Swagger marca en el esquema.

La respuesta de una actualización `200` devuelve el perfil actualizado. Si faltan
credenciales, la API responde `401 Unauthorized`; si los datos no superan la validación,
responde `400 Bad Request`. El cambio de contraseña no forma parte de este endpoint.
