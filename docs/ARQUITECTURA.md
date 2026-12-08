# Arquitectura

Este documento explica **cómo está organizado el proyecto, por qué, y dónde tocar para cada tipo de cambio.**

## 1. Visión general

```
┌────────────┐   POST /api/posicion    ┌──────────────────────────────────────────┐
│ GPS (ESP)  │ ──────────────────────▶ │              SERVIDOR (FastAPI)          │
│ id + clave │   JSON cada ~15 s       │                                          │
└────────────┘                         │  CONTROLADOR ─▶ SERVICIO ─▶ REPOSITORIO │──▶ SQLite
                                       │       │                                  │
┌────────────┐   WebSocket /ws/fleet   │       └─▶ FleetHub (difusión en vivo)    │
│ Navegador  │ ◀────────────────────── │                                          │
│ (mapa)     │   GET /api/fleet/latest │                                          │
└────────────┘ ──────────────────────▶ └──────────────────────────────────────────┘
```

## 2. MVC en este proyecto

MVC original: **Modelo** (datos), **Vista** (lo que ve el usuario), **Controlador** (recibe la acción y coordina). En una API web con tiempo real conviene añadir dos capas dentro del Modelo para que el código crezca ordenado:

| Capa | Carpeta | Responsabilidad | Regla |
|---|---|---|---|
| **Modelo (datos)** | `app/models/` | Forma y validación de los datos (`PositionIn`, `Position`, `Vehicle`, `FleetItem`) | Sin lógica de negocio ni SQL |
| **Modelo (acceso a datos)** | `app/repositories/` | Leer y escribir en la base de datos | **Único sitio con SQL** |
| **Modelo (negocio)** | `app/services/` | Reglas: autenticar el GPS, descartar puntos malos, estado en línea | No importa FastAPI; no conoce HTTP |
| **Controlador** | `app/controllers/` | Rutas HTTP/WebSocket: reciben, llaman al servicio, responden | Sin reglas de negocio |
| **Vista** | `app/views/` | Plantilla HTML, CSS y JavaScript del mapa | Solo presentación; los datos vienen de la API |

Archivos de apoyo: `config.py` (ajustes), `container.py` (ensamblado), `security.py` (credenciales), `errors.py` (errores de negocio), `realtime.py` (difusión WebSocket), `database.py` (conexión y migraciones).

**La regla que mantiene todo ordenado:** las dependencias solo apuntan hacia abajo.

```
Controlador ─▶ Servicio ─▶ Repositorio ─▶ Base de datos
```

Un controlador nunca escribe SQL; un servicio nunca devuelve una respuesta HTTP. Por eso, mañana puedes llamar `TrackingService.ingest()` desde un suscriptor MQTT o un script sin tocar nada más.

## 3. Recorrido de una posición (de punta a punta)

1. El firmware hace `POST /api/posicion` con `X-API-Key`. → `controllers/ingest_controller.py`
2. FastAPI valida el JSON contra `PositionIn` (rangos de lat/lon, tipos). Si falla → `422`.
3. El controlador llama a `TrackingService.ingest()` en un hilo aparte (SQLite es bloqueante). → `services/tracking_service.py`
4. El servicio, en orden:
   1. Busca el vehículo y compara la clave por hash en tiempo constante. Si no existe o no coincide → `InvalidDeviceCredentials` → `401` (la misma respuesta en ambos casos, para no revelar qué ids existen).
   2. Descarta coordenadas 0,0 y HDOP mayor a `MAX_HDOP` (responde `200` con `stored=false` para que el firmware no reintente en vano).
   3. Pone en 0 la velocidad menor a `STATIONARY_KMH` (un GPS quieto "tiembla").
   4. Interpreta la hora del GPS; si falta, es inválida o está en el futuro, usa la del servidor.
   5. Guarda vía `PositionRepository.add()`.
5. El controlador pasa el resultado a `FleetHub.broadcast()` → todos los navegadores conectados reciben `{"type":"update","item":{...}}`.
6. `views/static/js/map.js` mueve el marcador, alarga la estela y actualiza la lista.

Al abrir el mapa: `GET /api/fleet/latest` (estado actual) + `GET /api/vehicles/{id}/track?limit=N` (estela) + conexión WebSocket. Si el WebSocket se cae, reintenta con espera creciente (1 s → 15 s) y al reconectar vuelve a pedir el estado.

## 4. Modelo de datos

```
vehicles                          positions
────────                          ─────────
id           (PK, ej. "auto01")   id           (PK autoincremental)
name                              vehicle_id   (FK → vehicles.id)
plate                             lat, lon
api_key_hash (SHA-256)            speed_kmh, sats, hdop
active                            recorded_at  hora del GPS (UTC)
created_at                        received_at  hora de llegada al servidor (UTC)
                                  índice (vehicle_id, recorded_at)
```

Decisiones y su razón:

- **Dos horas por punto.** `recorded_at` es cuándo ocurrió; `received_at` es cuándo llegó. Hoy casi coinciden, pero cuando el GPS guarde puntos sin cobertura y los envíe luego, serán distintas. "Última posición" y "recorrido" se ordenan por `recorded_at`; "en línea" usa `received_at`.
- **Todo en UTC.** La hora local (Lima, UTC-5) se aplica solo al mostrar.
- **Claves guardadas con hash.** Si alguien obtiene el archivo de la base, no puede suplantar a tus GPS.
- **Una clave por vehículo.** Si un GPS se pierde o se compromete, se cambia solo esa clave.
- **Migraciones versionadas** (`PRAGMA user_version`): el esquema evoluciona sin borrar datos.

## 5. Seguridad

| Actor | Credencial | Qué puede |
|---|---|---|
| GPS | `X-API-Key` propia | Enviar posiciones **solo de su propio id** |
| Observador | Usuario/clave HTTP Basic (`VIEWER_*`) | Ver mapa, flota, recorridos, WebSocket |
| Administrador | `X-Admin-Key` (`ADMIN_KEY`) | Crear vehículos por API (deshabilitado si no se define) |

Sin `VIEWER_PASSWORD` el mapa queda abierto: válido en tu red local, **no** al exponerlo con ngrok o en un servidor.

## 6. Cómo ampliar (recetas)

### a) Añadir un dato nuevo del GPS (ej. rumbo o batería)
1. `models/position.py`: campo opcional en `PositionIn` y en `Position`.
2. `database.py`: nueva migración al final de `MIGRATIONS` (`ALTER TABLE positions ADD COLUMN heading REAL;`). No edites las anteriores.
3. `repositories/position_repository.py`: incluirlo en el `INSERT` y en `_row_to_position`.
4. `services/tracking_service.py`: pasarlo al crear `Position`.
5. Firmware: añadirlo al JSON. Mapa: mostrarlo en `map.js`.

### b) Ver el recorrido histórico en el mapa (siguiente funcionalidad natural)
- **Backend ya listo:** `GET /api/vehicles/{id}/track?since=&until=&limit=` (acepta hasta 5000 puntos).
- **Falta solo la vista:** en `map.html` un selector de vehículo y fechas; en `map.js` una función que llame al endpoint y dibuje la polilínea. Para recorridos largos conviene simplificar puntos (algoritmo Ramer–Douglas–Peucker) en un nuevo método del servicio.

### c) Geocercas y alertas (ej. "avisar si el auto sale de esta zona")
1. `models/geofence.py` (polígono o círculo) + migración con tabla `geofences`.
2. `repositories/geofence_repository.py`.
3. `services/geofence_service.py` con `check(position)`; se invoca desde `TrackingService.ingest()` tras guardar.
4. Si hay violación: `hub.broadcast(...)` con un mensaje `{"type":"alert",...}` y/o notificación (Telegram, correo). `map.js` ya distingue mensajes por `type`, solo agrega el caso `"alert"`.
5. `controllers/geofence_controller.py` para administrarlas y registrarlo en `main.py`.

### d) Recibir datos por otro canal (MQTT, TCP de un módem GSM, etc.)
Crea un proceso/consumidor que llame a `container.tracking.ingest(PositionIn(...), api_key)`. Toda la validación, filtros y guardado se reutilizan; solo cambia la "puerta de entrada".

### e) Pasar de SQLite a PostgreSQL (+ PostGIS)
Solo se tocan `database.py` y `repositories/`. Controladores, servicios y vista no cambian. PostGIS añade consultas geográficas (distancia, "dentro de polígono") muy útiles para geocercas.

### f) Varios procesos o servidores
`FleetHub` vive en memoria de un proceso. Sustitúyelo por una implementación con Redis Pub/Sub con los mismos métodos (`connect`, `disconnect`, `broadcast`) y cámbiala en `container.py`.

### g) Usuarios por cliente (cada cliente ve solo sus vehículos)
Hoy hay un único usuario observador. El paso siguiente es una tabla `users` y `vehicle_owner`, sesiones o JWT en `security.py`, y filtrar en `TrackingService.fleet()` según el usuario.

## 7. Convenciones

- **Dónde pongo X:** regla de negocio → `services/`; SQL → `repositories/`; ruta → `controllers/`; forma de datos → `models/`; algo visual → `views/`.
- **Errores de negocio:** se definen en `errors.py`, el servicio los lanza, `main.py` los traduce a HTTP.
- **Código en inglés, comentarios y documentación en español.** Las rutas del contrato con el firmware (`/api/posicion`, campos `kmh`, `ts`) se mantienen por compatibilidad.
- **Una migración nueva por cada cambio de esquema; nunca editar las anteriores.**
- **Toda funcionalidad nueva lleva su prueba** en `tests/`.

## 8. Limitaciones conocidas

- **SQLite** admite una escritura a la vez: sobra para decenas de vehículos reportando cada pocos segundos; para cientos o miles, migrar a PostgreSQL.
- **`FleetHub` en memoria** (ver recetas f).
- **Sin política de retención:** la tabla `positions` crece indefinidamente (un vehículo cada 15 s ≈ 5.760 filas/día). Cuando haga falta, añadir un borrado o archivado de datos antiguos.
- **No hay endpoint para desactivar vehículos:** el campo `active` existe y se respeta (responde `403`), pero hoy se cambia a mano en la base.
- **Un solo usuario observador** con HTTP Basic; sin HTTPS propio (se obtiene con ngrok o un proxy como Caddy/Nginx).
- **El mapa usa los mosaicos públicos de OpenStreetMap**, pensados para uso ligero; para producción contrata un proveedor de mosaicos.
- **Recorrido:** máximo 5000 puntos por consulta, sin simplificación todavía.

## 9. Pruebas

`tests/test_api.py` (23 pruebas) usa una base temporal por prueba y cubre: creación y duplicado de vehículos, autenticación de GPS y de observador, validación de rangos, descarte de puntos poco fiables, velocidad de deriva, horas inválidas o futuras, "última posición" por hora del GPS (datos tardíos no pisan datos nuevos), orden y filtros del recorrido, estado en línea/sin conexión, y entrega por WebSocket (incluida la protección con clave).

No cubren la interfaz del navegador: esa se comprobó manualmente con un navegador automatizado (mapa en vivo, selección, móvil y reconexión).
