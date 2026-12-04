# Backend del CMS: 3 APIs + MySQL 8

| Servicio | Módulo | Puerto local | Para qué |
|---|---|---|---|
| cms-api | `cms_api.main:app` | 8000 | Artículos, landing, plantillas, vlogs (Admin) y build (Generador/Vercel) |
| interfaz-api | `interfaz_api.main:app` | 8001 | Registro, login, comentarios y publicaciones del usuario; lectura pública |
| metricas-api | `metricas_api.main:app` | 8002 | Vistas, tiempo y reportes (Admin) |

Base de datos: **MySQL 8** (una base compartida). Esquema en `docs/schema.sql` (generado por `scripts/export_schema.py`).

## Correr en local

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
docker compose up -d db                               # MySQL 8 en localhost:3306
python scripts/init_env.py                            # .env con secretos aleatorios
python scripts/create_schema.py                       # crea las tablas
python scripts/seed_admin.py admin@correo.com 'contraseña-larga'

uvicorn cms_api.main:app --reload --port 8000
uvicorn interfaz_api.main:app --reload --port 8001
uvicorn metricas_api.main:app --reload --port 8002
```

Documentación interactiva: `/docs` en cada puerto.

## Pruebas

```bash
pytest -q       # 11 pruebas; usan SQLite temporal para ser rápidas

# Igual de importante: las mismas pruebas contra MySQL real (usa una base de PRUEBAS, se vacía):
TEST_DATABASE_URL='mysql+pymysql://cms:cms@localhost:3306/cms_test?charset=utf8mb4' pytest -q
```

## Flujo de autenticación

1. `POST /api/v1/auth/login` (interfaz-api) devuelve un JWT con scopes según el rol.
2. Ese mismo token se usa en cms-api y metricas-api (comparten `JWT_SECRET`).
3. Admin: scopes de `ADMIN_SCOPES`. Usuario: `USER_SCOPES`. Generador: `content:read`, con token aparte.

## Contratos nuevos (además de los 3 endpoints de artículos)

- **interfaz-api:** `auth/register`, `auth/login`, `me`, `categories`, `articles` (lista y detalle públicos), `articles/{slug}/comments`, `articles/{id}/comments` (POST), `me/comments`, `comments/{id}` (PATCH y DELETE), `me/articles` y `me/articles/{id}/publish`.
- **cms-api:** `articles` (lista admin), `authors` (lista admin), `build/landing`, `build/vlogs`, `landing/sections/{key}` (PUT), `templates` (GET y POST), `vlogs` (GET, POST y publish).
- **metricas-api:** `events/pageview`, `events/heartbeat`, `reports/summary`, `reports/top-articles`, `reports/views-by-day`.

Cada cambio que publica contenido (artículo, landing, vlog) llama al Deploy Hook de Vercel si `DEPLOY_HOOK_URL` está configurado.

## Flujo de token para el panel
El panel de Vercel pide el token JWT. Obtenlo con el login de interfaz-api (ver despliegue). Para pruebas locales sin login, `python scripts/make_token.py admin` genera uno con el `JWT_SECRET` de tu `.env`.

## Privacidad de métricas

El visitante se identifica con un ID aleatorio que genera el navegador. La base guarda solo `SHA-256(sal + ID)`. No se guardan IPs ni datos personales.

## Despliegue: Aiven (MySQL) + Render (APIs) + Vercel (frontend)

### 1. Base de datos en Aiven
1. Crea un servicio **MySQL 8** en Aiven. Anota host, puerto, usuario, contraseña y la base (por defecto `defaultdb`).
2. Descarga el certificado **CA** (`ca.pem`) desde la pestaña de conexión del servicio. Aiven exige TLS.
3. Crea el esquema desde tu máquina (o usa `create_schema.py`):
   ```bash
   export DATABASE_URL='mysql+pymysql://avnadmin:CONTRASEÑA@HOST.aivencloud.com:PUERTO/defaultdb?charset=utf8mb4'
   export DATABASE_SSL_CA="$(cat ca.pem)"        # o la ruta a ca.pem
   python scripts/create_schema.py
   python scripts/seed_admin.py admin@correo.com 'contraseña-larga'
   ```
   Si la contraseña tiene caracteres especiales, codifícalos en la URL (`@` → `%40`, `#` → `%23`, `/` → `%2F`).
   Alternativa: `mysql -h HOST -P PUERTO -u avnadmin -p --ssl-ca=ca.pem defaultdb < docs/schema.sql`.

### 2. Tres servicios web en Render (Docker)
Crea **tres** Web Services desde este repo, todos con el mismo Dockerfile. Cada uno solo cambia la variable `APP`:

| Servicio | `APP` | Health check |
|---|---|---|
| cms-api | `cms_api.main:app` | `/health` |
| interfaz-api | `interfaz_api.main:app` | `/health` |
| metricas-api | `metricas_api.main:app` | `/health` |

Variables de entorno (las tres, salvo donde se indique):
- `DATABASE_URL` → la URL de Aiven (`mysql+pymysql://...?charset=utf8mb4`).
- `DATABASE_SSL_CA` → el contenido de `ca.pem` pegado en una sola línea con `\n` en lugar de saltos de línea, o la ruta si usas un Secret File.
- `JWT_SECRET` → **el mismo valor en las tres** (32+ caracteres). Genéralo con `python -c "import secrets;print(secrets.token_hex(32))"`.
- `VISITOR_SALT` → 16+ caracteres (solo metricas-api lo usa, pero ponlo en todas).
- `CORS_ORIGINS` → la URL de Vercel, p. ej. `https://mi-cms.vercel.app`. Sin barra final.
- `CORS_ORIGIN_REGEX` (opcional) → para previews de Vercel: `https://mi-cms-[a-z0-9-]+\.vercel\.app`.
- `DEPLOY_HOOK_URL` (solo cms-api) → Deploy Hook de Vercel para reconstruir el sitio al publicar.

Render inyecta `PORT` automáticamente; el Dockerfile ya lo usa. Anota la URL de cada servicio (p. ej. `https://cms-api.onrender.com`).

Nota: el plan gratuito de Render "duerme" el servicio tras inactividad; la primera petición puede tardar ~30–60 s.

### 3. Frontend en Vercel
1. Importa la carpeta del frontend como proyecto (framework: Vite; build `npm run build`; output `dist`). El archivo `vercel.json` ya reescribe las rutas a `index.html`, así que recargar `/articulos` no da 404.
2. En **Settings → Environment Variables** define `VITE_API_URL=https://cms-api.onrender.com` (sin barra final).
3. Vuelve a desplegar. Las variables `VITE_*` se graban al compilar: si las cambias, necesitas un redeploy.

### 4. Conectar el Deploy Hook (opcional)
En Vercel: **Settings → Git → Deploy Hooks**, crea uno y pégalo en `DEPLOY_HOOK_URL` del cms-api.

### Verificación rápida
```bash
curl https://cms-api.onrender.com/health                      # {"status":"ok"}
# Obtén un token de admin desde el login de interfaz-api:
curl -X POST https://interfaz-api.onrender.com/api/v1/auth/login \
  -H 'Content-Type: application/json' -d '{"email":"admin@correo.com","password":"contraseña-larga"}'
```
Pega el `access_token` en el login del panel en Vercel.

### Qué falla y qué significa
- **"No se pudo conectar con la API… CORS"** → revisa `CORS_ORIGINS` en Render (debe coincidir exactamente con la URL de Vercel, con `https://`).
- **Errores de SSL / certificate verify failed** → `DATABASE_SSL_CA` falta o es otro certificado.
- **401 `invalid_signature`** → `JWT_SECRET` distinto entre servicios o entre el login y el panel.
- **Panel en `localhost`** → falta `VITE_API_URL` en Vercel (y redeploy).

## Pendiente antes de producción

- Rate limit en memoria: en producción usar Redis (un solo proceso no comparte contadores).
- Migraciones con Alembic en lugar de `create_all`.
- Vlogs: almacenamiento del video con URL firmada (S3 u otro). Hoy solo se registra la `s3_key`.
- Recuperación de contraseña y verificación de correo.
- Las pruebas corren en SQLite por defecto; antes de producción pasa también la suite con `TEST_DATABASE_URL` apuntando a MySQL.
