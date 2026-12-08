"""Grupos de geocercas (ej. «Comisarías», «Garajes», «Zonas prohibidas») para organizarlas y mostrarlas juntas."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

HEX_COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


@dataclass
class GeofenceGroup:
    id: int | None
    name: str
    color: str
    created_at: datetime
    zone_count: int = 0          # cuántas geocercas pertenecen al grupo


class GroupBase(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str = Field(default="#16a34a", pattern=HEX_COLOR_PATTERN)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El nombre del grupo no puede estar vacío")
        return value


class GroupCreate(GroupBase):
    """Datos para crear un grupo."""


class GroupUpdate(GroupBase):
    """Datos para modificar un grupo."""


class GroupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    color: str
    zone_count: int = 0
    created_at: datetime
