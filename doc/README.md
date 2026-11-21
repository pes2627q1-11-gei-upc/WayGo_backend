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
5. Consulta `GET /api/v1/vehicles/makes/` per escollir marca i model i `GET /api/v1/vehicles/charger-types/` per obtenir les opcions del desplegable. Envia fins a dos valors de connector amb la matrícula a `POST /api/v1/vehicles/`:

   ```json
   {
     "license_plate": "1234 ABC",
     "brand": "Tesla",
     "model": "Model 3",
     "charger_types": ["type_2", "ccs_combo_2"],
     "max_ac_power_kw": 11,
     "max_dc_power_kw": 170,
     "battery_capacity_kwh": 75
   }
   ```

Els camps `charger_types`, `max_ac_power_kw`, `max_dc_power_kw` i `battery_capacity_kwh` són opcionals. `charger_types` accepta una llista de zero, un o dos valors: `type_1`, `type_2`, `schuko`, `ccs_combo_1`, `ccs_combo_2`, `chademo`, `nacs` i `gb_t`. Els camps de potència s'expressen en kW i la capacitat en kWh. `image_url` conté el logo de marca de car-logos-dataset quan està disponible. Les rutes de vehicles requereixen un compte registrat; una sessió de convidat no pot registrar vehicles. La matrícula es desa en majúscules. `active` pertany a l'associació entre l'usuari i el vehicle: el primer vehicle de cada usuari es registra com a actiu i els següents com a inactius. Si dos usuaris associen la mateixa matrícula i model, cadascú conserva el seu valor de `active`; l'API només mostra els vehicles associats al compte autenticat. Si la matrícula ja existeix amb un altre model, l'API retorna `400`.

Para ejecutar los tests del registro de vehículos desde la raíz del repositorio, con el backend iniciado:

```powershell
docker compose --env-file .env -f backend/docker-compose.yml exec backend pytest apps/vehicles/test_vehicles.py
```

En un despliegue, OpenEV Data debe estar disponible para el backend. Configura `OPEN_EV_DATA_API_URL` en el entorno del servidor con la URL interna o accesible de ese servicio; `http://openev:8080` solo es válida dentro de este Compose local.

