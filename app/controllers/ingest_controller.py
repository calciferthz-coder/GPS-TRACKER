"""
CONTROLADOR: entrada de datos desde los dispositivos GPS.

Un controlador solo hace 3 cosas: recibir la petición, llamar al servicio y
devolver la respuesta. La lógica de negocio NO va aquí (va en services/).
"""
import logging

from fastapi import APIRouter, Header, Request
from starlette.concurrency import run_in_threadpool

from app.models.position import IngestResult, PositionIn
from app.security import get_container

router = APIRouter(prefix="/api", tags=["Dispositivos GPS"])
log = logging.getLogger("tracker.ingest")


@router.post(
    "/posicion",
    response_model=IngestResult,
    summary="El GPS envía su posición",
    description="Lo llama el firmware cada pocos segundos. Requiere la cabecera `X-API-Key` "
                "propia del vehículo. Devuelve 200 también cuando el punto se descarta por "
                "poco fiable (`stored=false`), para que el firmware no reintente en vano.",
)
async def ingest_position(payload: PositionIn, request: Request,
                          x_api_key: str = Header(default="")) -> IngestResult:
    c = get_container(request)
    # El servicio usa SQLite (bloqueante): se ejecuta en un hilo para no frenar el servidor.
    outcome = await run_in_threadpool(c.tracking.ingest, payload, x_api_key)
    if outcome.stored and outcome.item is not None:
        p = outcome.item.position
        log.info("%s: %.6f, %.6f  %.1f km/h  sats=%s hdop=%s",
                 payload.id, p.lat, p.lon, p.speed_kmh, p.sats, p.hdop)
        await c.hub.broadcast(outcome.item)  # avisa a los mapas abiertos
        try:  # una falla en las alertas nunca debe hacer fallar al GPS
            for alert in await run_in_threadpool(c.alerts.evaluate, payload.id, p):
                log.info("ALERTA %s: %s", alert.kind, alert.message)
                await c.hub.broadcast_alert(alert)
        except Exception:
            log.exception("Error evaluando alertas de %s", payload.id)
    else:
        log.info("%s: punto descartado (%s)", payload.id, outcome.reason)
    return IngestResult(stored=outcome.stored, reason=outcome.reason)
