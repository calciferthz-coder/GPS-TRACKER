"""
MODELO: posiciones GPS y estado de la flota.

`PositionIn`  = contrato con el DISPOSITIVO (lo que manda el firmware).
`Position`    = posición ya validada y guardada.
`FleetItem`   = vehículo + su última posición + si está en línea (lo que ve el mapa).

Si agregas un dato nuevo (ej. rumbo, batería):
  1. Añádelo a PositionIn (opcional) y a Position.
  2. Agrega una migración en database.py.
  3. Guárdalo en repositories/position_repository.py.
  4. Envíalo desde el firmware.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.vehicle import ID_PATTERN, Vehicle


class PositionIn(BaseModel):
    """Payload que envía el firmware. Los nombres son cortos para ahorrar bytes."""

    id: str = Field(min_length=1, max_length=40, pattern=ID_PATTERN, description="ID del vehículo")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    kmh: float | None = Field(default=None, ge=0, le=400, description="Velocidad en km/h")
    sats: int | None = Field(default=None, ge=0, le=60, description="Satélites en uso")
    hdop: float | None = Field(default=None, ge=0, le=100, description="Precisión (menor = mejor)")
    ts: str | None = Field(default=None, description="Hora UTC del GPS, ISO 8601")


class Position(BaseModel):
    id: int | None = None
    vehicle_id: str
    lat: float
    lon: float
    speed_kmh: float = 0.0
    sats: int | None = None
    hdop: float | None = None
    recorded_at: datetime  # hora del GPS
    received_at: datetime  # hora de llegada al servidor


class FleetItem(BaseModel):
    """Estado de un vehículo en este instante."""

    vehicle: Vehicle
    position: Position | None = None
    online: bool = False
    seconds_since_update: int | None = None


class IngestResult(BaseModel):
    """Respuesta al firmware. `ok=true` aunque se descarte un punto malo (no tiene sentido reintentarlo)."""

    ok: bool = True
    stored: bool
    reason: str | None = None
