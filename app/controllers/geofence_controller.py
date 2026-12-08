
"""
CONTROLADOR: gestión de lugares y geocercas.

GET   /api/geofences              lista lugares (observador)
GET   /api/geofences/{id}         consulta un lugar (observador)
POST  /api/geofences              registra un lugar (administrador)
PATCH /api/geofences/{id}         modifica un lugar (administrador)
PATCH /api/geofences/{id}/active  activa o desactiva (administrador)
"""

"""
CONTROLADOR: gestión de lugares y geocercas.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from app.models.geofence_schemas import (
    GeofenceActive,
    GeofenceCreate,
    GeofenceRead,
    GeofenceUpdate,
)
from app.security import get_container, require_admin, require_viewer

router = APIRouter(prefix="/api/geofences", tags=["Geocercas"])


@router.get("", response_model=list[GeofenceRead], dependencies=[Depends(require_viewer)])
def list_geofences(request: Request, only_active: bool = True, vehicle_id: str | None = None):
    return get_container(request).geofences.list(only_active=only_active, vehicle_id=vehicle_id)


@router.get("/{geofence_id}", response_model=GeofenceRead, dependencies=[Depends(require_viewer)])
def get_geofence(geofence_id: int, request: Request):
    return get_container(request).geofences.get(geofence_id)


@router.post("", response_model=GeofenceRead, status_code=201, dependencies=[Depends(require_admin)])
def create_geofence(data: GeofenceCreate, request: Request):
    return get_container(request).geofences.create(
        name=data.name,
        lat=data.lat,
        lon=data.lon,
        radius_m=data.radius_m,
        scope=data.scope,
        color=data.color,
        vehicle_ids=data.vehicle_ids,
        alert_on_enter=data.alert_on_enter,
        alert_on_exit=data.alert_on_exit,
        dwell_minutes=data.dwell_minutes,
        group_id=data.group_id,
    )


@router.patch("/{geofence_id}", response_model=GeofenceRead, dependencies=[Depends(require_admin)])
def update_geofence(geofence_id: int, data: GeofenceUpdate, request: Request):
    return get_container(request).geofences.update(
        geofence_id=geofence_id,
        name=data.name,
        lat=data.lat,
        lon=data.lon,
        radius_m=data.radius_m,
        scope=data.scope,
        color=data.color,
        vehicle_ids=data.vehicle_ids,
        alert_on_enter=data.alert_on_enter,
        alert_on_exit=data.alert_on_exit,
        dwell_minutes=data.dwell_minutes,
        group_id=data.group_id,
    )


@router.patch("/{geofence_id}/active", response_model=GeofenceRead, dependencies=[Depends(require_admin)])
def set_geofence_active(geofence_id: int, data: GeofenceActive, request: Request):
    return get_container(request).geofences.set_active(geofence_id=geofence_id, active=data.active)


@router.delete("/{geofence_id}", status_code=204, dependencies=[Depends(require_admin)])
def delete_geofence(geofence_id: int, request: Request):
    get_container(request).geofences.delete(geofence_id=geofence_id)


@router.get("/analysis/visits", dependencies=[Depends(require_viewer)])
def analyze_geofence_visits(
    request: Request,
    since: datetime,
    until: datetime,
    vehicle_id: str | None = None,
    geofence_id: int | None = None,
):
    since = since.replace(tzinfo=timezone.utc) if since.tzinfo is None else since.astimezone(timezone.utc)
    until = until.replace(tzinfo=timezone.utc) if until.tzinfo is None else until.astimezone(timezone.utc)
    try:
        return get_container(request).tracking.analyze_geofence_visits(
            since=since, until=until, vehicle_id=vehicle_id, geofence_id=geofence_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc