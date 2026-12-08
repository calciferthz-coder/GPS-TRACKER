
"""
CONTROLADOR: gestión de vehículos.

GET   /api/vehicles        lista (observador)
GET   /api/vehicles/{id}   detalle (observador)
POST  /api/vehicles        registra uno nuevo (administrador)
PATCH /api/vehicles/{id}   modifica su nombre (administrador)
"""

from fastapi import APIRouter, Depends, Request

from app.models.vehicle import (
    Vehicle,
    VehicleCreate,
    VehicleCreated,
    VehicleRename,
)
from app.security import get_container, require_admin, require_viewer

router = APIRouter(prefix="/api/vehicles", tags=["Vehículos"])


@router.get(
    "",
    response_model=list[Vehicle],
    dependencies=[Depends(require_viewer)]
)
def list_vehicles(request: Request):
    return get_container(request).vehicles.list()


@router.get(
    "/{vehicle_id}",
    response_model=Vehicle,
    dependencies=[Depends(require_viewer)]
)
def get_vehicle(vehicle_id: str, request: Request):
    return get_container(request).vehicles.get(vehicle_id)


@router.post(
    "",
    response_model=VehicleCreated,
    status_code=201,
    dependencies=[Depends(require_admin)],
    summary="Registrar un vehículo",
    description="Requiere la cabecera X-Admin-Key."
)
def create_vehicle(data: VehicleCreate, request: Request):
    return get_container(request).vehicles.register(data)


@router.patch(
    "/{vehicle_id}",
    response_model=Vehicle,
    dependencies=[Depends(require_admin)],
    summary="Cambiar el nombre de un vehículo",
    description="Requiere la cabecera X-Admin-Key."
)
def rename_vehicle(
    vehicle_id: str,
    data: VehicleRename,
    request: Request
):
    return get_container(request).vehicles.rename(
        vehicle_id=vehicle_id,
        name=data.name
    )
