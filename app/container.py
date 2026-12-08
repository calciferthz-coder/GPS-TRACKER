
"""
Contenedor de dependencias: aquí se "enchufa" cada pieza con las demás.

    Settings ─┬─> Repositorios ──> Servicios ──> (los usan los Controladores)
              └─> FleetHub

Es el ÚNICO sitio donde se construyen los objetos. Para cambiar de SQLite a
PostgreSQL, o de WebSocket a Redis, solo se cambia aquí.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings
from app.database import init_db
from app.realtime import FleetHub

# Repositorios
from app.repositories.position_repository import PositionRepository
from app.repositories.vehicle_repository import VehicleRepository
from app.repositories.maintenance_repository import MaintenanceRepository
from app.repositories.geofence_repository import GeofenceRepository
from app.repositories.alert_repository import AlertRepository
from app.repositories.geofence_group_repository import GeofenceGroupRepository

# Servicios
from app.services.tracking_service import TrackingService
from app.services.vehicle_service import VehicleService
from app.services.maintenance_service import MaintenanceService
from app.services.geofence_service import GeofenceService
from app.services.alert_service import AlertService
from app.services.geofence_group_service import GeofenceGroupService


@dataclass
class Container:
    settings: Settings
    vehicles: VehicleService
    tracking: TrackingService
    hub: FleetHub
    maintenance: MaintenanceService
    geofences: GeofenceService
    geofence_groups: GeofenceGroupService
    alerts: AlertService


def build_container(settings: Settings) -> Container:
    # Inicializar SQLite y aplicar migraciones pendientes
    init_db(settings.db_path)

    # Repositorios
    vehicle_repo = VehicleRepository(settings.db_path)
    position_repo = PositionRepository(settings.db_path)
    maintenance_repo = MaintenanceRepository(settings.db_path)
    geofence_repo = GeofenceRepository(settings.db_path)
    group_repo = GeofenceGroupRepository(settings.db_path)

    # Servicios
    return Container(
        settings=settings,

        vehicles=VehicleService(vehicle_repo),

        tracking=TrackingService(
            settings,
            vehicle_repo,
            position_repo,
            geofence_repo,
        ),

        hub=FleetHub(),

        maintenance=MaintenanceService(
            maintenance_repo,
            position_repo
        ),

        geofences=GeofenceService(geofence_repo, vehicle_repo, group_repo),
        geofence_groups=GeofenceGroupService(group_repo),

        alerts=AlertService(AlertRepository(settings.db_path), geofence_repo, vehicle_repo),
    )
