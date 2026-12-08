"""API administrativa para mantenimiento. Todos los endpoints requieren X-Admin-Key."""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.models.maintenance import (
    MaintenanceConfigIn, MaintenanceConfigOut, MaintenancePreviewOut, MaintenanceRunOut
)
from app.security import get_container, require_admin
from fastapi import Query

router = APIRouter(
    prefix="/api/admin/maintenance",
    tags=["Administración - Mantenimiento"],
    dependencies=[Depends(require_admin)],
)


@router.get("/config", response_model=MaintenanceConfigOut)
def get_config(request: Request):
    return get_container(request).maintenance.config()


@router.put("/config", response_model=MaintenanceConfigOut)
def update_config(data: MaintenanceConfigIn, request: Request):
    return get_container(request).maintenance.save_config(data)


@router.get("/preview", response_model=MaintenancePreviewOut)
def preview(request: Request, retention_days: int | None = Query(default=None, ge=1, le=3650)):
    try:
        return get_container(request).maintenance.preview(retention_days)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/run")
def run_maintenance(
    retention_days: int | None = Query(default=None, ge=1, le=3650),
    container = Depends(get_container),
    admin = Depends(require_admin),
):
    return container.maintenance.run_manual(retention_days)


@router.get("/runs", response_model=list[MaintenanceRunOut])
def list_runs(request: Request, limit: int = Query(default=50, ge=1, le=200)):
    return get_container(request).maintenance.runs(limit)
