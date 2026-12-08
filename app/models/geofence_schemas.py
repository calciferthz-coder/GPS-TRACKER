"""Esquemas Pydantic para las operaciones HTTP de geocercas."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

GeofenceScope = Literal["all", "specific"]
HEX_COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


class GeofenceBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_m: float = Field(default=100.0, gt=0, le=100_000)
    scope: GeofenceScope = Field(default="all")
    color: str = Field(default="#16a34a", pattern=HEX_COLOR_PATTERN)
    vehicle_ids: list[str] = Field(default_factory=list)
    alert_on_enter: bool = False
    alert_on_exit: bool = False
    dwell_minutes: int | None = Field(default=None, ge=1, le=1440)
    group_id: int | None = Field(default=None, ge=1)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El nombre no puede estar vacío")
        return value

    @field_validator("vehicle_ids")
    @classmethod
    def normalize_vehicle_ids(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for vid in value:
            cleaned = vid.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
        return result

    @model_validator(mode="after")
    def check_scope_vehicles(self):
        if self.scope == "all":
            self.vehicle_ids = []
        elif not self.vehicle_ids:
            raise ValueError(
                "Debes seleccionar al menos un vehículo cuando el alcance es 'Vehículos específicos'."
            )
        return self


class GeofenceCreate(GeofenceBase):
    """Datos para registrar una geocerca."""


class GeofenceUpdate(GeofenceBase):
    """Datos para modificar una geocerca."""


class GeofenceActive(BaseModel):
    """Activar o desactivar una geocerca."""
    active: bool


class GeofenceRead(BaseModel):
    """Respuesta pública de una geocerca."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    lat: float
    lon: float
    radius_m: float
    active: bool
    scope: GeofenceScope
    color: str
    vehicle_ids: list[str]
    alert_on_enter: bool = False
    alert_on_exit: bool = False
    dwell_minutes: int | None = None
    group_id: int | None = None
    created_at: datetime