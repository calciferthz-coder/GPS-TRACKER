"""Contratos HTTP para configuración y ejecuciones de mantenimiento."""
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class MaintenanceConfigIn(BaseModel):
    enabled: bool = False
    retention_days: int = Field(default=30, ge=1, le=3650)
    interval_days: int = Field(default=7, ge=1, le=365)
    run_hour: int = Field(default=2, ge=0, le=23)
    run_minute: int = Field(default=0, ge=0, le=59)


class MaintenanceConfigOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    enabled: bool
    retention_days: int
    interval_days: int
    run_hour: int
    run_minute: int
    timezone: str
    next_run_at: datetime | None
    updated_at: datetime


class MaintenancePreviewOut(BaseModel):
    cutoff_at: datetime
    retention_days: int
    removable_records: int


class MaintenanceRunOut(BaseModel):
    id: int
    started_at: datetime
    finished_at: datetime | None
    cutoff_at: datetime
    deleted_count: int
    trigger: str
    status: str
    message: str | None