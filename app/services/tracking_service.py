
"""
SERVICIO de seguimiento: el corazón del negocio.

  - ingest()          : recibe, valida y guarda posiciones GPS.
  - fleet()           : estado actual de todos los vehículos.
  - track()           : recorrido histórico de un vehículo.
  - activity_days()   : días con actividad GPS.
  - geofence analysis : análisis futuro de visitas a geocercas.

La lógica de negocio permanece en este servicio.
"""
from __future__ import annotations

import logging
import math
from zoneinfo import ZoneInfo
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.config import Settings
from app.crypto import verify_key
from app.errors import (
    InvalidDeviceCredentials,
    VehicleDisabled,
    VehicleNotFound,
)
from app.models.position import FleetItem, Position, PositionIn
from app.models.vehicle import Vehicle
from app.repositories.position_repository import PositionRepository
from app.repositories.vehicle_repository import VehicleRepository
from app.repositories.geofence_repository import GeofenceRepository
from app.timeutil import from_iso, utcnow

log = logging.getLogger("tracker.service")

MAX_FUTURE_SKEW = timedelta(minutes=5)
LIMA_TZ = ZoneInfo("America/Lima")
MAX_GEOFENCE_GAP = timedelta(minutes=2)
EARTH_RADIUS_M = 6_371_000

@dataclass
class IngestOutcome:
    stored: bool
    reason: str | None = None
    item: FleetItem | None = None


class TrackingService:
    def __init__(
        self,
        settings: Settings,
        vehicles: VehicleRepository,
        positions: PositionRepository,
        geofences: GeofenceRepository,
    ):
        self.settings = settings
        self.vehicles = vehicles
        self.positions = positions
        self.geofences = geofences

    # ------------------------------------------------------------------ ingesta
    def ingest(self, payload: PositionIn, api_key: str) -> IngestOutcome:
        found = self.vehicles.get_with_key_hash(payload.id)

        if found is None or not verify_key(api_key, found[1]):
            log.warning(
                "Credenciales inválidas para el dispositivo '%s'",
                payload.id,
            )
            raise InvalidDeviceCredentials(payload.id)

        vehicle = found[0]

        if not vehicle.active:
            raise VehicleDisabled(vehicle.id)

        if payload.lat == 0 and payload.lon == 0:
            return IngestOutcome(
                stored=False,
                reason="coordenadas 0,0 (sin fix real)",
            )

        if payload.hdop is not None and payload.hdop > self.settings.max_hdop:
            return IngestOutcome(
                stored=False,
                reason=f"HDOP {payload.hdop} > {self.settings.max_hdop}",
            )

        now = utcnow()
        speed = payload.kmh or 0.0

        if speed < self.settings.stationary_kmh:
            speed = 0.0

        recorded_at = self._parse_gps_time(payload.ts, now)

        position = self.positions.add(
            Position(
                vehicle_id=vehicle.id,
                lat=payload.lat,
                lon=payload.lon,
                speed_kmh=speed,
                sats=payload.sats,
                hdop=payload.hdop,
                recorded_at=recorded_at,
                received_at=now,
            )
        )

        return IngestOutcome(
            stored=True,
            item=self._fleet_item(vehicle, position, now),
        )

    @staticmethod
    def _parse_gps_time(ts: str | None, now: datetime) -> datetime:
        if not ts:
            return now

        try:
            parsed = from_iso(ts)
        except ValueError:
            return now

        return now if parsed > now + MAX_FUTURE_SKEW else parsed

    # ----------------------------------------------------------------- consultas
    def fleet(self) -> list[FleetItem]:
        now = utcnow()
        latest = self.positions.latest_per_vehicle()

        return [
            self._fleet_item(v, latest.get(v.id), now)
            for v in self.vehicles.list(only_active=True)
        ]

    def track(
        self,
        vehicle_id: str,
        since: datetime | None,
        until: datetime | None,
        limit: int,
    ) -> list[Position]:
        if self.vehicles.get(vehicle_id) is None:
            raise VehicleNotFound(vehicle_id)

        return self.positions.track(vehicle_id, since, until, limit)

    # ------------------------------------------------------------------ helpers
    def _fleet_item(
        self,
        vehicle: Vehicle,
        position: Position | None,
        now: datetime,
    ) -> FleetItem:
        if position is None:
            return FleetItem(vehicle=vehicle)

        age = max(0, int((now - position.received_at).total_seconds()))

        return FleetItem(
            vehicle=vehicle,
            position=position,
            online=age <= self.settings.offline_after_s,
            seconds_since_update=age,
        )

    def activity_days(
        self,
        vehicle_id: str,
        year: int,
        month: int,
    ) -> list[dict]:
        """Días del mes que tienen posiciones GPS registradas."""
        if self.vehicles.get(vehicle_id) is None:
            raise VehicleNotFound(vehicle_id)

        return self.positions.activity_days(vehicle_id, year, month)

    # --------------------------------------------------------- geofence analysis

    def analyze_geofence_visits(
        self,
        since: datetime,
        until: datetime,
        vehicle_id: str | None = None,
        geofence_id: int | None = None,
    ) -> list[dict]:
        """
        Analiza visitas retrospectivas a geocercas.

        Filtros:
        - vehicle_id: analiza un taxi o todos.
        - geofence_id: analiza una geocerca o todas las activas.

        Si se indica una geocerca concreta, también permite analizarla
        aunque esté inactiva, para consultar su historial.
        """

        if since >= until:
            raise ValueError("La fecha inicial debe ser anterior a la fecha final.")

        # Seleccionar vehículos.
        if vehicle_id is not None:
            vehicle = self.vehicles.get(vehicle_id)

            if vehicle is None:
                raise VehicleNotFound(vehicle_id)

            vehicles = [vehicle]
            positions = self.positions.track_for_analysis(
                vehicle_id,
                since,
                until,
            )
        else:
            vehicles = self.vehicles.list(only_active=False)
            positions = self.positions.track_for_analysis_all(
                since,
                until,
            )

        # Seleccionar geocercas.
        if geofence_id is not None:
            geofence = self.geofences.get(geofence_id)

            if geofence is None:
                raise ValueError("La geocerca seleccionada no existe.")

            geofences = [geofence]
        else:
            geofences = self.geofences.list(only_active=True)

        vehicle_names = {
            vehicle.id: vehicle.name
            for vehicle in vehicles
        }

        # Agrupar posiciones por vehículo.
        positions_by_vehicle: dict[str, list[Position]] = {}

        for position in positions:
            positions_by_vehicle.setdefault(
                position.vehicle_id,
                [],
            ).append(position)

        results = []

        for geofence in geofences:
            for vehicle in vehicles:
                if geofence.scope == "specific" and vehicle.id not in geofence.vehicle_ids:
                    continue
                vehicle_positions = positions_by_vehicle.get(vehicle.id, [])
                if not vehicle_positions:
                    continue

                visits = self._analyze_one_geofence(
                    vehicle_positions,
                    geofence,
                )

                for visit in visits:
                    visit["vehicle_id"] = vehicle.id
                    visit["vehicle_name"] = vehicle_names[vehicle.id]
                    visit["geofence_id"] = geofence.id
                    visit["geofence_name"] = geofence.name

                    results.append(visit)

        results.sort(
            key=lambda item: (
                item["entry_at"] or "",
                item["vehicle_id"],
                item["geofence_id"],
            )
        )

        return results

    @staticmethod
    def _distance_to_geofence(
        lat1: float,
        lon1: float,
        lat2: float,
        lon2: float,
    ) -> float:
        """Distancia en metros mediante la fórmula de Haversine."""

        lat1_rad = math.radians(lat1)
        lat2_rad = math.radians(lat2)

        delta_lat = math.radians(lat2 - lat1)
        delta_lon = math.radians(lon2 - lon1)

        a = (
            math.sin(delta_lat / 2) ** 2
            + math.cos(lat1_rad)
            * math.cos(lat2_rad)
            * math.sin(delta_lon / 2) ** 2
        )

        return EARTH_RADIUS_M * 2 * math.atan2(
            math.sqrt(a),
            math.sqrt(1 - a),
        )

    @staticmethod
    def _geofence_local_time(value: datetime | None) -> str | None:
        """Convierte una fecha a ISO 8601 en la zona horaria de Lima."""

        if value is None:
            return None

        if value.tzinfo is None:
            value = value.replace(tzinfo=ZoneInfo("UTC"))

        return value.astimezone(LIMA_TZ).isoformat()

    def _analyze_one_geofence(
        self,
        positions: list[Position],
        geofence,
    ) -> list[dict]:
        """
        Detecta los intervalos de permanencia de un vehículo
        dentro de una geocerca.
        """

        visits = []

        ordered = sorted(
            positions,
            key=lambda position: position.recorded_at,
        )

        inside_visit = False
        entry_at = None
        last_inside_at = None
        entry_observed = False
        previous_at = None

        def finish_visit(
            exit_at: datetime | None,
            exit_observed: bool,
        ):
            nonlocal inside_visit
            nonlocal entry_at
            nonlocal last_inside_at
            nonlocal entry_observed

            if not inside_visit:
                return

            end_at = exit_at or last_inside_at

            duration = max(
                0,
                int((end_at - entry_at).total_seconds()),
            )

            complete = entry_observed and exit_observed

            visits.append({
                "entry_at": self._geofence_local_time(entry_at),
                "exit_at": self._geofence_local_time(exit_at),
                "duration_seconds": duration,
                "duration_minutes": round(duration / 60, 2),
                "status": "complete" if complete else "incomplete",
                "entry_observed": entry_observed,
                "exit_observed": exit_observed,
            })

            inside_visit = False
            entry_at = None
            last_inside_at = None
            entry_observed = False

        for position in ordered:
            current_at = position.recorded_at

            distance = self._distance_to_geofence(
                position.lat,
                position.lon,
                geofence.lat,
                geofence.lon,
            )

            is_inside = distance <= geofence.radius_m

            # Detectar interrupciones en la recepción de posiciones.
            if (
                previous_at is not None
                and current_at - previous_at > MAX_GEOFENCE_GAP
            ):
                if inside_visit:
                    finish_visit(
                        exit_at=None,
                        exit_observed=False,
                    )

                # No conocemos qué sucedió durante el intervalo perdido.
                if is_inside:
                    inside_visit = True
                    entry_at = current_at
                    last_inside_at = current_at
                    entry_observed = False

                previous_at = current_at
                continue

            if not inside_visit and is_inside:
                # Se observó el paso desde fuera hacia dentro.
                inside_visit = True
                entry_at = current_at
                last_inside_at = current_at
                entry_observed = previous_at is not None

            elif inside_visit and is_inside:
                last_inside_at = current_at

            elif inside_visit and not is_inside:
                # Se observó una posición fuera del radio.
                finish_visit(
                    exit_at=current_at,
                    exit_observed=True,
                )

            previous_at = current_at

        # Si el período termina mientras el taxi sigue dentro,
        # no podemos afirmar que haya salido.
        if inside_visit:
            finish_visit(
                exit_at=None,
                exit_observed=False,
            )

        return visits