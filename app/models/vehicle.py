"""
MODELO: vehículos.

Aquí viven los "moldes" de datos relacionados con vehículos (pydantic):
validan lo que entra y definen lo que sale por la API.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from pydantic import BaseModel, Field, field_validator

# Letras, números, guion y guion bajo: seguro para URLs y para el firmware.
ID_PATTERN = r"^[A-Za-z0-9_-]+$"


class VehicleCreate(BaseModel):
    """Datos para registrar un vehículo nuevo."""

    id: str = Field(min_length=1, max_length=40, pattern=ID_PATTERN, examples=["auto01"])
    name: str = Field(min_length=1, max_length=80, examples=["Camioneta blanca"])
    plate: str | None = Field(default=None, max_length=20, examples=["ABC-123"])
    # Opcional: si no se envía, el servidor genera una clave segura.
    api_key: str | None = Field(default=None, min_length=8, max_length=128)


class Vehicle(BaseModel):
    """Vehículo tal como se muestra al exterior (nunca incluye la clave)."""

    id: str
    name: str
    plate: str | None = None
    active: bool = True
    created_at: datetime


class VehicleCreated(Vehicle):
    """Respuesta al crear: la clave en texto plano se muestra UNA sola vez."""

    api_key: str

class VehicleRename(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=80,
        examples=["Taxi 01"]
    )

class VehicleRename(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=80,
        examples=["Taxi 01"]
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El nombre del vehículo no puede estar vacío")
        return value