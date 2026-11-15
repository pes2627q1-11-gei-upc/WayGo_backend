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

## OpenEV Data y registro de vehículos

El `docker-compose.yml` del backend incluye OpenEV Data como un servicio más. Al iniciar WayGo, Docker descarga la imagen del servidor y este descarga la última base de datos publicada. Por tanto, para el desarrollo local no hace falta clonar ni iniciar OpenEV Data en otro Compose. Se necesita conexión a Internet la primera vez que se inicia el servicio.

1. Copia `.env.example` a `.env` en la raíz del repositorio y completa los valores locales indicados arriba.
2. Desde la raíz de WayGo, inicia el stack con el comando de la sección «Backend con Docker»:

   ```powershell
   docker compose --env-file .env -f backend/docker-compose.yml up --build
   ```

3. Espera a que los servicios estén listos. El backend espera a que OpenEV Data responda en la red interna de Docker como `http://openev:8080`; no hace falta publicar otro puerto en Windows.
4. Abre Swagger en `http://localhost:8080/api/docs/` e inicia sesión con un usuario registrado y verificado usando `POST /api/auth/login/`. Pulsa **Authorize** e introduce `Bearer ` seguido del token `access`.
5. Ejecuta `GET /api/v1/vehicles/makes/` para cargar el catálogo y `POST /api/v1/vehicles/` para registrar un vehículo:

   ```json
   {
     "license_plate": "1234 ABC",
     "brand": "Tesla",
     "model": "Model 3"
   }
   ```

Las rutas de vehículos requieren una cuenta registrada; una sesión de invitado no puede registrar vehículos. La matrícula se guarda en mayúsculas. `active` pertenece a la asociación entre el usuario y el vehículo: el primer vehículo de cada usuario se registra como activo y los siguientes como inactivos. Si dos usuarios asocian la misma matrícula y modelo, cada uno conserva su propio valor de `active`; la API solo muestra los vehículos asociados a la cuenta autenticada. Si la matrícula ya existe con otro modelo, la API devuelve `400`. La respuesta de registro y consulta incluye `image_url`, que por ahora siempre es `null`.

Para ejecutar los tests del registro de vehículos desde la raíz del repositorio, con el backend iniciado:

```powershell
docker compose --env-file .env -f backend/docker-compose.yml exec backend pytest apps/vehicles/test_vehicles.py
```

En un despliegue, OpenEV Data debe estar disponible para el backend. Configura `OPEN_EV_DATA_API_URL` en el entorno del servidor con la URL interna o accesible de ese servicio; `http://openev:8080` solo es válida dentro de este Compose local.

