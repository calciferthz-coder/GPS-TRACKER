"""
CONTROLADOR: consultas de seguimiento (lo que usa el mapa).

  GET /api/fleet/latest              estado actual de TODOS los vehículos
  GET /api/vehicles/{id}/track       recorrido de un vehículo (con filtro de fechas)
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request

from app.models.position import FleetItem, Position
from app.security import get_container, require_viewer

router = APIRouter(prefix="/api", tags=["Seguimiento"], dependencies=[Depends(require_viewer)])


def _as_utc(dt: datetime | None) -> datetime | None:
    """Si el cliente envía una fecha sin zona horaria, se interpreta como UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@router.get("/fleet/latest", response_model=list[FleetItem], summary="Estado actual de la flota")
def fleet_latest(request: Request):
    return get_container(request).tracking.fleet()


@router.get("/vehicles/{vehicle_id}/track", response_model=list[Position],
            summary="Recorrido de un vehículo",
            description="Puntos en orden cronológico. `since`/`until` en ISO 8601 UTC "
                        "(ej. `2026-10-21T00:00:00Z`). Si hay más de `limit` puntos, devuelve los más recientes.")
def vehicle_track(vehicle_id: str, request: Request,
                  since: datetime | None = None,
                  until: datetime | None = None,
                  limit: int = Query(default=500, ge=1, le=5000)):
    return get_container(request).tracking.track(vehicle_id, _as_utc(since), _as_utc(until), limit)

@router.get(
    "/vehicles/{vehicle_id}/activity",
    summary="Días con actividad GPS",
    description="Devuelve los días del mes que tienen posiciones registradas, según la hora de Lima."
)
def vehicle_activity(
    vehicle_id: str,
    request: Request,
    year: int = Query(ge=1, le=9998),
    month: int = Query(ge=1, le=12),
):
    return get_container(request).tracking.activity_days(
        vehicle_id,
        year,
        month,
    )