# Dendron — Plataforma de gestión forestal y cruce catastral

Demo Full Stack para dar de alta fincas forestales, validar sus geometrías, calcular superficies reales en cualquier punto de España y cruzarlas con las parcelas del servicio público WFS INSPIRE del Catastro.

---

## Estructura del repositorio

```text
.
├── .github/workflows/ci.yml  # Integración continua (Ruff + Pytest + Vite build)
├── docker-compose.yml        # PostgreSQL 16 con volumen persistente y healthcheck
├── .env.example              # Variables de entorno (DATABASE_URL, CATASTRO_WFS_URL, RED_NATURA_WFS_URL)
├── resultados.json           # Respuestas de la Parte A en el formato exacto del enunciado
├── RESULTADOS.md             # Explicación, decisiones y comprobaciones de la Parte A
├── AI_LOG.md                 # Herramientas de IA usadas y casos reales corregidos
├── backend/
│   ├── pyproject.toml        # Dependencias y configuración de pytest y ruff
│   ├── requirements.txt      # Dependencias de Python listas para pip
│   ├── app/
│   │   ├── config.py         # Configuración por variables de entorno
│   │   ├── database.py       # Conexión SQLAlchemy 2.0 a PostgreSQL
│   │   ├── models.py         # Tablas fincas, finca_parcelas, finca_red_natura y finca_capas
│   │   ├── schemas.py        # Contratos de entrada/salida Pydantic v2
│   │   ├── main.py           # API FastAPI (POST/GET/DELETE /fincas + modo ?background=true)
│   │   └── services/
│   │       ├── geo.py        # Validación CRS/WKT, reproyección y áreas en metros
│   │       ├── catastro.py   # Cliente WFS del Catastro y parser GML seguro
│   │       ├── red_natura.py # Cliente WFS oficial Red Natura 2000 (IEPNB / MITECO)
│   │       └── analysis.py   # Recorte exacto de parcelas y espacios protegidos
│   ├── scripts/
│   │   └── parte_a.py        # Comando CLI que genera resultados.json
│   └── tests/                # Suite de 49 tests offline con pytest y respx
└── frontend/                 # Interfaz web en React (Vite) + Leaflet (vista satélite por defecto)
```

---

## Requisitos previos

- **Python 3.11 o superior** (probado con Python 3.12).
- **Node.js 20 o superior** (probado con Node.js 22).
- **Docker** con Docker Compose (en Windows, Docker Desktop en modo **Linux containers**).

---

## Cómo ejecutar el proyecto

### 1. Levantar PostgreSQL con Docker

```bash
docker compose up -d
```

Opcionalmente copia `.env.example` a `.env` si quieres personalizar credenciales o puertos (los valores por defecto coinciden con `docker-compose.yml`).

### 2. Preparar el entorno Python

```bash
python -m venv .venv
```

En **Windows (PowerShell)**:
```powershell
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```

En **Linux / macOS**:
```bash
source .venv/bin/activate
pip install -r backend/requirements.txt
```

### 3. Ejecutar la Parte A (generación de `resultados.json`)

```bash
python backend/scripts/parte_a.py --verbose
```

El comando consulta el servicio público del Catastro (usando `CATASTRO_WFS_URL` si está definida), realiza todos los cálculos de la Parte A y escribe [resultados.json](resultados.json) en la raíz del repositorio. En [RESULTADOS.md](RESULTADOS.md) se detallan los números obtenidos y las comprobaciones realizadas.

### 4. Arrancar la API (FastAPI)

```bash
uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
```

- API disponible en `http://localhost:8000`
- Documentación OpenAPI interactiva en `http://localhost:8000/docs`
- Comprobación de salud: `GET http://localhost:8000/health`

Las tablas de PostgreSQL (`fincas`, `finca_parcelas`, `finca_capas`) se crean automáticamente al arrancar la API.

#### Simular fallos del Catastro mediante `CATASTRO_WFS_URL`

La dirección del Catastro se lee dinámicamente desde la variable de entorno `CATASTRO_WFS_URL` (por defecto `http://ovc.catastro.meh.es/INSPIRE/wfsCP.aspx`). Por ejemplo, para simular un servicio caído:

```bash
# Linux / macOS
CATASTRO_WFS_URL=http://127.0.0.1:9999/roto uvicorn app.main:app --app-dir backend --port 8000
```

```powershell
# Windows (PowerShell)
$env:CATASTRO_WFS_URL="http://127.0.0.1:9999/roto"
uvicorn app.main:app --app-dir backend --port 8000
```

En ese escenario, `POST /fincas` devuelve `201`, calcula la superficie de la finca y la guarda igualmente en PostgreSQL con la capa `catastro` en estado `fallida` y el motivo registrado.

### 5. Ejecutar los tests automatizados (offline, sin depender del Catastro real)

```bash
pytest backend/tests --rootdir=backend -c backend/pyproject.toml
```

La suite ejecuta **49 tests** en menos de 2 segundos usando mocks HTTP (`respx`) y SQLite en memoria (cubriendo geoespacial, Catastro, Red Natura 2000, API síncrona y modo en segundo plano). También se puede verificar el estilo y posibles errores estáticos con:

```bash
ruff check backend
```

### 6. Arrancar el frontend (React + Leaflet)

En otra terminal:

```bash
cd frontend
npm install
npm run dev
```

Abre `http://localhost:5173` en el navegador. Si ejecutas la API en otro puerto o host, crea `frontend/.env` a partir de `frontend/.env.example` ajustando `VITE_API_URL`.

---

## Contrato de la API

| Método y ruta | Descripción | Respuesta |
| --- | --- | --- |
| `POST /fincas` | Valida CRS y WKT, calcula superficie y cruces (Catastro + Red Natura 2000), y guarda la finca. Admite `?background=true` para guardar al instante y analizar en segundo plano. | `201` con el detalle de la finca, o `4xx` con `{"detail": "mensaje"}` si la entrada no es válida. |
| `GET /fincas` | Lista las fincas guardadas. | `200` con `[{"id", "nombre", "superficie_ha"}]`. |
| `GET /fincas/{id}` | Devuelve el detalle completo de una finca (parcelas recortadas, capas y GeoJSON). | `200` con la finca, o `404` con `{"detail": "..."}` si no existe. |
| `DELETE /fincas/{id}` | Elimina una finca guardada junto con sus parcelas y capas asociadas (utilidad para la UI). | `204` sin contenido, o `404` con `{"detail": "..."}` si no existe. |

Ejemplo de alta de «Los Pinarejos»:

```bash
curl -X POST http://localhost:8000/fincas \
  -H "Content-Type: application/json" \
  -d '{
    "nombre": "Los Pinarejos",
    "crs": "EPSG:23030",
    "geometria": "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, 578228.48 4456065.50, 578008.48 4456065.50, 578008.48 4456265.50, 577778.48 4456265.50, 577778.48 4455865.50))"
  }'
```

---

## Decisiones técnicas y por qué se tomaron

1. **Un único motor geoespacial compartido entre la Parte A y la API:**
   Tanto `backend/scripts/parte_a.py` como `POST /fincas` llaman exactamente a los mismos módulos (`geo.py`, `catastro.py`, `analysis.py`). Así se garantiza que `resultados.json` y la aplicación web producen resultados idénticos y que cualquier corrección se aplica en un solo sitio.

2. **Selección dinámica de huso ETRS89 / UTM (`EPSG:25828` a `EPSG:25831`) para recortes y superficies:**
   - Nunca se calculan áreas sobre grados (`EPSG:4258` / `EPSG:4326`).
   - Tampoco se fija `EPSG:25830` para toda España, porque en zonas de otros husos introduce errores importantes (en la parcela de Tenerife de la Parte A, fijar el huso 30 provoca un error de `+8.37 ha`, un `+4.30 %`).
   - Frente a recortar en grados y medir en geodésica directa, proyectar al huso ETRS89/UTM del centroide asegura aditividad exacta en las intersecciones (`0.0000 m²` de diferencia entre la finca y la suma de parcelas recortadas) y máxima coherencia con el sistema métrico en el que el Catastro calcula `cp:areaValue`. En `geo.py` se conserva igualmente `calculate_geodesic_area_m2` sobre el elipsoide GRS80 como comprobación cruzada.

3. **Validación estricta sin autorreparación y errores siempre en texto claro:**
   - Si falta el CRS (`null` o vacío) o no se reconoce, la finca se rechaza sin asumir ningún sistema.
   - Si el polígono es inválido (por ejemplo, auto-intersección), se rechaza explicando el motivo sin ejecutar `make_valid` ni `buffer(0)` sobre la entrada del usuario, porque cualquier reparación altera silenciosamente la superficie.
   - También se rechazan coordenadas en metros etiquetadas por error con un CRS geográfico (`EPSG:4326` / `EPSG:4258`).
   - En FastAPI se registró un manejador propio de `RequestValidationError` para que incluso un JSON mal formado devuelva siempre `{"detail": "mensaje"}` como texto legible en español (y no la lista técnica de diccionarios que devuelve Pydantic por defecto).

4. **Cliente WFS del Catastro tolerante a fallos y seguro frente a XML malicioso:**
   - Respeta el orden `LAT_MIN,LON_MIN,LAT_MAX,LON_MAX` en el parámetro `bbox` para `EPSG::4258` e invierte los pares de `gml:posList` a `(lon, lat)` al construir polígonos Shapely (soportando también huecos `gml:interior` y `MultiPolygon`).
   - Parsea el XML con `defusedxml` e inspecciona el contenido aunque el HTTP sea `200`, diferenciando `FeatureCollection` (`ok`), `ExceptionReport` con «No records founded» (`vacio`) y cualquier otro error, timeout o respuesta no XML (`fallida`).
   - `get_settings()` lee las variables de entorno en cada invocación (sin `@lru_cache`) para que sobreescribir `CATASTRO_WFS_URL` en tests o en la evaluación automática surta efecto inmediato.

5. **Modelo relacional en PostgreSQL sin dependencias pesadas:**
   - Tres tablas normalizadas (`fincas`, `finca_parcelas`, `finca_capas`) con `ON DELETE CASCADE`.
   - `finca_capas` está pensada como lista extensible para añadir futuras capas (por ejemplo, Red Natura 2000) sin cambiar el esquema de `fincas`.
   - Guardar el GeoJSON ya reproyectado a `EPSG:4258` en columnas `JSON` evita necesitar la extensión PostGIS para esta demo y permite ejecutar todos los tests de integración sobre SQLite en memoria en menos de un segundo.

6. **Frontend ligero en React (Vite) + Leaflet directo:**
   - Se utiliza `leaflet` directamente dentro de `MapView.jsx` en lugar de wrappers externos para evitar problemas de compatibilidad entre versiones de React y tener control directo sobre `fitBounds`, cambio de capa base (OpenStreetMap y vista satélite), popups y resaltado sincronizado al pulsar filas de la tabla.
   - Se incluyen accesos directos de ejemplo (*Los Pinarejos* y *finca inválida*) para facilitar la prueba manual sin tener que copiar WKT largos.

---

## Opcionales implementados

Además de los requisitos obligatorios, se han incluido los tres puntos opcionales sin alterar el contrato esperado por la corrección automática:

1. **Cruce con Red Natura 2000 (MITECO):** consulta en vivo el servicio WFS oficial del IEPNB/MITECO (`https://iepnb.gob.es/geoserver/RN2000/ows`, capa `RN2000:rn2000`, configurable vía `RED_NATURA_WFS_URL` y `RED_NATURA_ENABLED`), recorta la intersección exacta en UTM y añade la capa `red_natura_2000` junto con el listado `red_natura_2000`. En «Los Pinarejos», aunque el BBOX del MITECO devuelve el gran polígono de *Serranía de Cuenca* (`ES4230014`), el recorte exacto descarta correctamente el falso positivo porque la finca queda en un enclave no protegido a `425 m` del borde del espacio (`estado: "vacio"`). En cambio, en el ejemplo incluido de Tenerife (`EPSG:4326`, huso UTM 28) detecta e intersecta al `100 %` tanto `ES7020069 — Las Lagunetas (LIC/ZEC)` como `ES0000107 — Montes y cumbre de Tenerife (ZEPA)`. Es igual de tolerante a fallos que el Catastro y se visualiza como capa activable en el mapa.
2. **Análisis en segundo plano sin bloquear la API (modo opt-in):** `POST /fincas?background=true` valida geometría y CRS, guarda la finca al instante con estado `pendiente` y ejecuta el cruce con `BackgroundTasks` mientras la interfaz refresca automáticamente al completar. Por defecto (`background=false`), `POST /fincas` sigue siendo síncrono para garantizar compatibilidad total con cualquier test automático que espere las parcelas inmediatamente en la respuesta `201`.
3. **Integración continua (GitHub Actions):** el flujo [.github/workflows/ci.yml](.github/workflows/ci.yml) ejecuta en cada `push` y `pull_request` el linter `ruff`, los 49 tests offline con `pytest` y la compilación de producción de React con Vite (`npm run build`).

---

## Limitaciones actuales

- **Límite de superficie por petición del WFS del Catastro:** el servicio INSPIRE del Catastro rechaza rectángulos envolventes demasiado grandes (aprox. > 1–4 km² según carga del servidor). Actualmente ese caso queda registrado de forma segura como capa `fallida` con el mensaje devuelto por el Catastro, pero no se subdivide el BBOX automáticamente.
- **Cola en proceso para segundo plano:** `BackgroundTasks` de FastAPI es ideal para una demo sin infraestructura extra, pero si el proceso se reinicia a mitad de un análisis en curso, esa tarea no se reencola automáticamente (en producción usaría Celery/ARQ sobre Redis).
- **Sin botón de reintento para capas fallidas:** si una finca se guarda con alguna capa en estado `fallida`, hoy no existe un endpoint `POST /fincas/{id}/reanalizar` para relanzar el cruce cuando el servicio externo se recupere.
- **Fincas muy extensas que cruzan dos husos UTM:** se proyecta al huso del centroide de la finca; es muy preciso para fincas forestales habituales, pero para polígonos de decenas de kilómetros cruzando un meridiano de cambio de huso sería mejor calcular áreas geodésicas tras densificar aristas.
- **Sin migraciones versionadas ni PostGIS:** las tablas se inicializan con `Base.metadata.create_all` y no hay índices espaciales en base de datos para búsquedas geográficas entre fincas.

---

## Qué haría con más tiempo

1. **Worker dedicado y botón de reintento:** sustituir `BackgroundTasks` por una cola persistente (Redis + ARQ/Celery) y añadir un botón de «Reintentar análisis» para capas que hayan fallado.
2. **Teselado automático del BBOX:** dividir automáticamente las fincas grandes en sub-rectángulos compatibles con los límites del WFS del Catastro, deduplicando las parcelas por referencia catastral antes de recortar.
3. **Cartografía local / caché espacial para Red Natura 2000:** cargar la capa oficial del MITECO en PostGIS con índice espacial `GIST` para resolver el cruce ambiental en milisegundos sin depender de la latencia del WFS externo.
4. **Migraciones con Alembic y tests E2E:** añadir migraciones versionadas para evolución del esquema y pruebas Playwright sobre la interfaz completa.
