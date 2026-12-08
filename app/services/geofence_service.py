"""SERVICIO de geocercas: reglas de negocio sobre lugares, radios y asignaciones."""
from __future__ import annotations

import math
import re

from app.errors import GeofenceNotFound, InvalidGeofenceData
from app.models.geofence import Geofence, GeofenceScope
from app.repositories.geofence_group_repository import GeofenceGroupRepository
from app.repositories.geofence_repository import GeofenceRepository
from app.repositories.vehicle_repository import VehicleRepository
from app.timeutil import utcnow

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class GeofenceService:
    DEFAULT_RADIUS_M = 100.0

    def __init__(self, geofences: GeofenceRepository, vehicles: VehicleRepository,
                 groups: GeofenceGroupRepository | None = None):
        self.geofences = geofences
        self.vehicles = vehicles
        self.groups = groups

    def _validate(
        self,
        name: str,
        lat: float,
        lon: float,
        radius_m: float,
        scope: GeofenceScope,
        color: str,
        vehicle_ids: list[str] | None,
    ) -> tuple[str, float, float, float, GeofenceScope, str, list[str]]:
        name = name.strip() if isinstance(name, str) else ""
        if not name:
            raise InvalidGeofenceData("El nombre no puede estar vacío")

        try:
            lat = float(lat)
            lon = float(lon)
            radius_m = float(radius_m)
        except (TypeError, ValueError):
            raise InvalidGeofenceData("Las coordenadas y el radio deben ser números válidos")

        if not all(math.isfinite(value) for value in (lat, lon, radius_m)):
            raise InvalidGeofenceData("No se permiten valores infinitos o inválidos")

        if not -90 <= lat <= 90:
            raise InvalidGeofenceData("La latitud debe estar entre -90 y 90")

        if not -180 <= lon <= 180:
            raise InvalidGeofenceData("La longitud debe estar entre -180 y 180")

        if radius_m <= 0 or radius_m > 100_000:
            raise InvalidGeofenceData("El radio debe estar entre 1 y 100,000 metros")

        if scope not in ("all", "specific"):
            raise InvalidGeofenceData("El alcance debe ser 'all' o 'specific'")

        clean_color = (color or "#16a34a").strip()
        if not HEX_COLOR_RE.match(clean_color):
            raise InvalidGeofenceData("El color debe ser hexadecimal (#RRGGBB)")

        normalized_ids: list[str] = []
        if scope == "specific":
            for vid in vehicle_ids or []:
                cleaned = vid.strip()
                if cleaned and cleaned not in normalized_ids:
                    if not self.vehicles.exists(cleaned):
                        raise InvalidGeofenceData(f"El vehículo '{cleaned}' no existe")
                    normalized_ids.append(cleaned)
            if not normalized_ids:
                raise InvalidGeofenceData("Selecciona al menos un vehículo para esta geocerca")

        return name, lat, lon, radius_m, scope, clean_color, normalized_ids

    @staticmethod
    def _clean_dwell(value: int | None) -> int | None:
        """Minutos máximos dentro de la zona antes de avisar (None = no avisar)."""
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 1440:
            raise InvalidGeofenceData("El tiempo de permanencia debe estar entre 1 y 1440 minutos")
        return value

    def _check_group(self, group_id: int | None) -> int | None:
        """El grupo (si se indica) debe existir. None = geocerca sin grupo."""
        if group_id is None:
            return None
        if isinstance(group_id, bool) or not isinstance(group_id, int) or self.groups is None \
                or not self.groups.exists(group_id):
            raise InvalidGeofenceData("El grupo seleccionado no existe")
        return group_id

    def create(
        self,
        name: str,
        lat: float,
        lon: float,
        radius_m: float = DEFAULT_RADIUS_M,
        scope: GeofenceScope = "all",
        color: str = "#16a34a",
        vehicle_ids: list[str] | None = None,
        alert_on_enter: bool = False,
        alert_on_exit: bool = False,
        dwell_minutes: int | None = None,
        group_id: int | None = None,
    ) -> Geofence:
        name, lat, lon, radius_m, scope, color, clean_ids = self._validate(
            name, lat, lon, radius_m, scope, color, vehicle_ids
        )
        return self.geofences.add(
            name=name,
            lat=lat,
            lon=lon,
            radius_m=radius_m,
            created_at=utcnow(),
            scope=scope,
            color=color,
            vehicle_ids=clean_ids,
            alert_on_enter=bool(alert_on_enter),
            alert_on_exit=bool(alert_on_exit),
            dwell_minutes=self._clean_dwell(dwell_minutes),
            group_id=self._check_group(group_id),
        )

    def get(self, geofence_id: int) -> Geofence:
        geofence = self.geofences.get(geofence_id)
        if geofence is None:
            raise GeofenceNotFound(f"No existe la geocerca con ID {geofence_id}")
        return geofence

    def list(self, only_active: bool = True, vehicle_id: str | None = None) -> list[Geofence]:
        return self.geofences.list(only_active=only_active, vehicle_id=vehicle_id)

    def update(
        self,
        geofence_id: int,
        name: str,
        lat: float,
        lon: float,
        radius_m: float,
        scope: GeofenceScope = "all",
        color: str = "#16a34a",
        vehicle_ids: list[str] | None = None,
        alert_on_enter: bool = False,
        alert_on_exit: bool = False,
        dwell_minutes: int | None = None,
        group_id: int | None = None,
    ) -> Geofence:
        name, lat, lon, radius_m, scope, color, clean_ids = self._validate(
            name, lat, lon, radius_m, scope, color, vehicle_ids
        )
        updated = self.geofences.update(
            geofence_id=geofence_id,
            name=name,
            lat=lat,
            lon=lon,
            radius_m=radius_m,
            scope=scope,
            color=color,
            vehicle_ids=clean_ids,
            updated_at=utcnow(),
            alert_on_enter=bool(alert_on_enter),
            alert_on_exit=bool(alert_on_exit),
            dwell_minutes=self._clean_dwell(dwell_minutes),
            group_id=self._check_group(group_id),
        )
        if not updated:
            raise GeofenceNotFound(f"No existe la geocerca con ID {geofence_id}")
        return self.get(geofence_id)

    def set_active(self, geofence_id: int, active: bool) -> Geofence:
        if not isinstance(active, bool):
            raise InvalidGeofenceData("El estado activo debe ser verdadero o falso")
        updated = self.geofences.set_active(geofence_id, active)
        if not updated:
            raise GeofenceNotFound(f"No existe la geocerca con ID {geofence_id}")
        return self.get(geofence_id)

    def delete(self, geofence_id: int) -> None:
        deleted = self.geofences.delete(geofence_id)
        if not deleted:
            raise GeofenceNotFound(f"No existe la geocerca con ID {geofence_id}")