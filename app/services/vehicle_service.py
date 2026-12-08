
"""
SERVICIO de vehículos: reglas de negocio sobre vehículos.
No sabe de HTTP ni de SQL: usa el repositorio y lanza errores de dominio.
"""
from __future__ import annotations

from app.crypto import generate_key, hash_key
from app.errors import VehicleAlreadyExists, VehicleNotFound
from app.models.vehicle import Vehicle, VehicleCreate, VehicleCreated
from app.repositories.vehicle_repository import VehicleRepository
from app.timeutil import utcnow


class VehicleService:
    def __init__(self, vehicles: VehicleRepository):
        self.vehicles = vehicles

    def register(self, data: VehicleCreate) -> VehicleCreated:
        if self.vehicles.exists(data.id):
            raise VehicleAlreadyExists(data.id)

        api_key = data.api_key or generate_key()

        vehicle = self.vehicles.add(
            vehicle_id=data.id,
            name=data.name,
            plate=data.plate,
            api_key_hash=hash_key(api_key),
            created_at=utcnow(),
        )

        return VehicleCreated(**vehicle.model_dump(), api_key=api_key)

    def get(self, vehicle_id: str) -> Vehicle:
        vehicle = self.vehicles.get(vehicle_id)

        if vehicle is None:
            raise VehicleNotFound(vehicle_id)

        return vehicle

    def list(self) -> list[Vehicle]:
        return self.vehicles.list(only_active=True)

    def rename(self, vehicle_id: str, name: str) -> Vehicle:
        """
        Cambia únicamente el nombre del vehículo.
        """
        name = name.strip()

        if not name:
            raise ValueError("El nombre no puede estar vacío")

        updated = self.vehicles.update_name(vehicle_id, name)

        if not updated:
            raise VehicleNotFound(vehicle_id)

        return self.get(vehicle_id)
