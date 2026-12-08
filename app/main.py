"""
Punto de entrada de la aplicación.

    uvicorn app.main:app --host 0.0.0.0 --port 8000 --env-file .env

Arquitectura (MVC adaptado a FastAPI):

    firmware / navegador
            │
    ┌───────▼────────┐
    │  CONTROLADORES │  app/controllers/   reciben la petición y devuelven la respuesta
    └───────┬────────┘
    ┌───────▼────────┐
    │   SERVICIOS    │  app/services/      reglas de negocio (validar, filtrar, decidir)
    └───────┬────────┘
    ┌───────▼────────┐
    │  REPOSITORIOS  │  app/repositories/  único sitio con SQL
    └───────┬────────┘
            ▼
         SQLite        app/database.py

    MODELOS  app/models/  los datos y su validación (pydantic)
    VISTAS   app/views/   plantilla HTML + CSS + JS del mapa

Más detalle en docs/ARQUITECTURA.md
"""
import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, load_settings
from app.container import build_container
from app.controllers import (
    ingest_controller,
    realtime_controller,
    tracking_controller,
    vehicle_controller,
    view_controller,
    maintenance_controller,
    geofence_controller,
    geofence_group_controller,
    alert_controller,
)
from app.errors import (
    InvalidDeviceCredentials,
    VehicleAlreadyExists,
    VehicleDisabled,
    VehicleNotFound,
    GeofenceNotFound,
    InvalidGeofenceData,
    GeofenceGroupNotFound,
    GeofenceGroupAlreadyExists,
)

VIEWS_DIR = Path(__file__).resolve().parent / "views"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("tracker")


async def _maintenance_loop(container):
    """Comprueba cada minuto si existe una limpieza automática vencida."""
    while True:
        try:
            result = await asyncio.to_thread(container.maintenance.run_if_due)
            if result:      
                log.info("Limpieza automática completada: %s registros eliminados", result["deleted_count"])
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Error durante la limpieza automática")
        await asyncio.sleep(60)

async def _dwell_loop(container):
    """Cada 30 s revisa permanencias que deban generar alertas; cada 6 h borra las alertas antiguas."""
    last_purge = float("-inf")
    while True:
        try:
            if time.monotonic() - last_purge >= 6 * 3600:
                last_purge = time.monotonic()
                removed = await asyncio.to_thread(
                    container.alerts.purge_old, container.settings.alerts_retention_days)
                if removed:
                    log.info("Limpieza de alertas: %s alertas antiguas eliminadas", removed)

            alerts = await asyncio.to_thread(container.alerts.sweep_dwell)

            for alert in alerts:
                log.info("ALERTA %s: %s", alert.kind, alert.message)
                await container.hub.broadcast_alert(alert)

        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Error durante la revisión de permanencias")

        await asyncio.sleep(30)


def _register_error_handlers(app: FastAPI) -> None:
    mapping = {
        InvalidDeviceCredentials: (401, "Credenciales de dispositivo inválidas"),
        VehicleDisabled: (403, "Vehículo desactivado"),
        VehicleAlreadyExists: (409, "Ya existe un vehículo con ese id"),
        VehicleNotFound: (404, "Vehículo no encontrado"),
        GeofenceNotFound: (404, "Geocerca no encontrada"),
        InvalidGeofenceData: (422, "Los datos de la geocerca no son válidos"),
        GeofenceGroupNotFound: (404, "Grupo de geocercas no encontrado"),
        GeofenceGroupAlreadyExists: (409, "Ya existe un grupo con ese nombre"),
    }
    for exc_type, (status, message) in mapping.items():
        def handler(request: Request, exc: Exception, status=status, message=message):
            return JSONResponse(status_code=status, content={"detail": message})
        app.add_exception_handler(exc_type, handler)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    if settings.admin_key == "admin":
        log.warning("ADMIN_KEY usa el valor por defecto 'admin': defínela en .env antes de exponer el servidor.")
    if not settings.viewer_password:
        log.warning("VIEWER_PASSWORD está vacío: cualquiera con acceso a la red puede ver la flota.")
    container = build_container(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        maintenance_task = asyncio.create_task(
            _maintenance_loop(container),
            name="gps-maintenance"
        )

        dwell_task = asyncio.create_task(
            _dwell_loop(container),
            name="gps-dwell"
        )

        try:
            yield
        finally:
            maintenance_task.cancel()
            dwell_task.cancel()

            for task in (maintenance_task, dwell_task):
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(
        title="GPS Tracker",
        version="1.1.0",
        description="Seguimiento de vehículos en tiempo real.",
        lifespan=lifespan,
    )
    app.state.container = container
    app.mount("/static", StaticFiles(directory=VIEWS_DIR / "static"), name="static")

    for module in (
    ingest_controller,
    vehicle_controller,
    tracking_controller,
    realtime_controller,
    view_controller,
    maintenance_controller,
    geofence_controller,
    geofence_group_controller,
    alert_controller,
    ):
        app.include_router(module.router)

    _register_error_handlers(app)
    return app


app = create_app()
