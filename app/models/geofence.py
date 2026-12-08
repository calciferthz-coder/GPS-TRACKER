"""Modelo interno de datos de una geocerca."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

GeofenceScope = Literal["all", "specific"]


@dataclass
class Geofence:
    id: int | None
    name: str
    lat: float
    lon: float
    radius_m: float
    active: bool
    created_at: datetime
    scope: GeofenceScope = "all"
    color: str = "#16a34a"
    vehicle_ids: list[str] = field(default_factory=list)
    alert_on_enter: bool = False
    alert_on_exit: bool = False
    dwell_minutes: int | None = None  # None = sin alerta de permanencia
    group_id: int | None = None       # grupo al que pertenece (None = sin grupo)