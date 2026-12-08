"""
MODELO: alertas generadas por las reglas de las geocercas.

Tipos de alerta (`kind`):
  enter -> el vehículo ENTRÓ en la zona      (ej. zona restringida)
  exit  -> el vehículo SALIÓ de la zona      (ej. límite de la ciudad)
  dwell -> lleva demasiado tiempo en la zona (ej. comisaría, bar)
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, computed_field

AlertKind = Literal["enter", "exit", "dwell"]


class Alert(BaseModel):
    id: int | None = None
    vehicle_id: str
    vehicle_name: str | None = None
    geofence_id: int | None = None
    geofence_name: str
    kind: AlertKind
    message: str
    lat: float | None = None
    lon: float | None = None
    occurred_at: datetime
    acknowledged_at: datetime | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def severity(self) -> str:
        """Para el color en pantalla: dwell = peligro, exit = aviso, enter = informativa."""
        return {"dwell": "danger", "exit": "warning", "enter": "info"}[self.kind]


class AlertSummary(BaseModel):
    pending: int
    by_vehicle: dict[str, int] = {}   # pendientes por vehículo
    retention_days: int = 0            # 0 = se conservan siempre
