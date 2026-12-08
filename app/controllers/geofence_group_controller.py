"""
CONTROLADOR: grupos de geocercas.

GET    /api/geofence-groups        lista los grupos con su número de zonas (observador)
POST   /api/geofence-groups        crea un grupo (administrador)
PATCH  /api/geofence-groups/{id}   renombra / cambia el color (administrador)
DELETE /api/geofence-groups/{id}   elimina el grupo; sus zonas quedan «sin grupo» (administrador)
"""
from fastapi import APIRouter, Depends, Request

from app.models.geofence_group import GroupCreate, GroupRead, GroupUpdate
from app.security import get_container, require_admin, require_viewer

router = APIRouter(prefix="/api/geofence-groups", tags=["Grupos de geocercas"])


@router.get("", response_model=list[GroupRead], dependencies=[Depends(require_viewer)])
def list_groups(request: Request):
    return get_container(request).geofence_groups.list()


@router.post("", response_model=GroupRead, status_code=201, dependencies=[Depends(require_admin)])
def create_group(data: GroupCreate, request: Request):
    return get_container(request).geofence_groups.create(name=data.name, color=data.color)


@router.patch("/{group_id}", response_model=GroupRead, dependencies=[Depends(require_admin)])
def update_group(group_id: int, data: GroupUpdate, request: Request):
    return get_container(request).geofence_groups.update(group_id, name=data.name, color=data.color)


@router.delete("/{group_id}", status_code=204, dependencies=[Depends(require_admin)])
def delete_group(group_id: int, request: Request):
    get_container(request).geofence_groups.delete(group_id)
