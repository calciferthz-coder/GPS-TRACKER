"""
CONTROLADOR: alertas de geocercas.

GET  /api/alerts?status=pending|all&vehicle_id=auto01&kind=exit   lista alertas (observador)
GET  /api/alerts/summary                                          pendientes en total y por vehículo
POST /api/alerts/ack-all[?vehicle_id=auto01]                      marca como vistas (todas o las de un vehículo)
POST /api/alerts/{id}/ack                                         marca una como vista
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.models.alert import Alert, AlertKind, AlertSummary
from app.security import get_container, require_viewer

router = APIRouter(prefix="/api/alerts", tags=["Alertas"], dependencies=[Depends(require_viewer)])


@router.get("", response_model=list[Alert])
def list_alerts(request: Request,
                status: Literal["pending", "all"] = "pending",
                vehicle_id: str | None = Query(default=None, max_length=40),
                kind: AlertKind | None = None,
                limit: int = Query(default=100, ge=1, le=500)):
    return get_container(request).alerts.list(
        pending_only=status == "pending", limit=limit, vehicle_id=vehicle_id, kind=kind)


@router.get("/summary", response_model=AlertSummary)
def alerts_summary(request: Request):
    c = get_container(request)
    return AlertSummary(
        pending=c.alerts.pending_count(),
        by_vehicle=c.alerts.pending_by_vehicle(),
        retention_days=c.settings.alerts_retention_days,
    )


@router.post("/ack-all")
def acknowledge_all(request: Request, vehicle_id: str | None = Query(default=None, max_length=40)):
    return {"acknowledged": get_container(request).alerts.acknowledge_all(vehicle_id)}


@router.post("/{alert_id}/ack", status_code=204)
def acknowledge(alert_id: int, request: Request):
    if not get_container(request).alerts.acknowledge(alert_id):
        raise HTTPException(status_code=404, detail="Alerta no encontrada")
