"""
SERVICIO de alertas: decide cuándo una posición GPS genera un aviso.

Reglas (se configuran en cada geocerca):
  - alert_on_exit   : avisa cuando el vehículo SALE de la zona   (límite de la ciudad)
  - alert_on_enter  : avisa cuando el vehículo ENTRA en la zona  (zona restringida)
  - dwell_minutes   : avisa si lleva más de N minutos dentro     (comisaría, bar)

Detalles para evitar falsas alarmas:
  - La primera vez que se ve a un vehículo respecto a una zona solo se registra su estado, sin avisar.
  - Histéresis: para considerarlo "fuera" debe pasar el radio + un margen (5 %, mínimo 15 m),
    así el ruido del GPS en el borde no dispara salidas/entradas repetidas.
  - La permanencia se avisa UNA vez por visita y también se revisa cada 30 s (`sweep_dwell`),
    por si el equipo deja de reportar mientras sigue dentro.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

from app.models.alert import Alert, AlertKind
from app.models.geofence import Geofence
from app.models.position import Position
from app.repositories.alert_repository import AlertRepository, Presence
from app.repositories.geofence_repository import GeofenceRepository
from app.repositories.vehicle_repository import VehicleRepository
from app.timeutil import from_iso, utcnow


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia en metros entre dos coordenadas (fórmula de Haversine)."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class AlertService:
    EXIT_MARGIN_MIN_M = 15.0
    EXIT_MARGIN_RATIO = 0.05
    MAX_CLOCK_SKEW = timedelta(minutes=10)

    def __init__(self, alerts: AlertRepository, geofences: GeofenceRepository, vehicles: VehicleRepository):
        self.alerts = alerts
        self.geofences = geofences
        self.vehicles = vehicles

    @classmethod
    def _event_time(cls, position: Position) -> datetime:
        """Hora del evento: la del GPS, salvo que su reloj esté desajustado (ej. GPS recién encendido
        que reporta el año 2000). En ese caso se usa la hora del servidor, para que la alerta no
        quede fuera de orden ni sea borrada por la limpieza."""
        if abs(position.recorded_at - position.received_at) <= cls.MAX_CLOCK_SKEW:
            return position.recorded_at
        return position.received_at

    # ---------- evaluación en cada posición ----------
    def evaluate(self, vehicle_id: str, position: Position) -> list[Alert]:
        vehicle = self.vehicles.get(vehicle_id)
        label = vehicle.name if vehicle else vehicle_id
        zones = self.geofences.list(only_active=True, vehicle_id=vehicle_id)
        known = self.alerts.get_presence(vehicle_id)

        current_ids = {z.id for z in zones}
        self.alerts.delete_presence(vehicle_id, [gid for gid in known if gid not in current_ids])

        when = self._event_time(position)
        created: list[Alert] = []
        for zone in zones:
            dist = _distance_m(position.lat, position.lon, zone.lat, zone.lon)
            prev = known.get(zone.id)

            if prev is None:  # primera vez: solo se aprende el estado
                self.alerts.save_presence(vehicle_id, zone.id, Presence(dist <= zone.radius_m, when))
                continue

            margin = max(self.EXIT_MARGIN_MIN_M, zone.radius_m * self.EXIT_MARGIN_RATIO)
            inside = dist <= zone.radius_m + margin if prev.inside else dist <= zone.radius_m

            if inside and not prev.inside:
                self.alerts.save_presence(vehicle_id, zone.id, Presence(True, when))
                if zone.alert_on_enter:
                    created.append(self._emit(vehicle_id, label, zone, "enter", f"{label} entró en «{zone.name}»", position.lat, position.lon, when))
            elif not inside and prev.inside:
                self.alerts.save_presence(vehicle_id, zone.id, Presence(False, when))
                if zone.alert_on_exit:
                    created.append(self._emit(vehicle_id, label, zone, "exit", f"{label} salió de «{zone.name}»", position.lat, position.lon, when))
            elif inside and zone.dwell_minutes and not prev.dwell_alerted:
                minutes = (when - prev.since).total_seconds() / 60
                if minutes >= zone.dwell_minutes and self.alerts.claim_dwell(vehicle_id, zone.id):
                    created.append(self._emit(vehicle_id, label, zone, "dwell",
                                              f"{label} lleva {int(minutes)} min en «{zone.name}»",
                                              position.lat, position.lon, when))
        return created

    # ---------- barrido periódico de permanencias ----------
    def sweep_dwell(self, now: datetime | None = None) -> list[Alert]:
        now = now or utcnow()
        created: list[Alert] = []
        for row in self.alerts.dwell_candidates():
            since = from_iso(row["since"])
            minutes = (now - since).total_seconds() / 60
            if minutes < row["dwell_minutes"] or not self.alerts.claim_dwell(row["vehicle_id"], row["geofence_id"]):
                continue
            name = row["vehicle_name"] or row["vehicle_id"]
            created.append(self.alerts.add(Alert(
                vehicle_id=row["vehicle_id"], vehicle_name=name,
                geofence_id=row["geofence_id"], geofence_name=row["geofence_name"], kind="dwell",
                message=f"{name} lleva {int(minutes)} min en «{row['geofence_name']}»",
                lat=row["lat"], lon=row["lon"], occurred_at=now,
            )))
        return created

    def _emit(self, vehicle_id: str, label: str, zone: Geofence, kind: AlertKind, message: str,
              lat: float, lon: float, when: datetime) -> Alert:
        return self.alerts.add(Alert(
            vehicle_id=vehicle_id, vehicle_name=label, geofence_id=zone.id, geofence_name=zone.name,
            kind=kind, message=message, lat=lat, lon=lon, occurred_at=when,
        ))

    # ---------- consulta y gestión ----------
    def list(self, pending_only: bool = True, limit: int = 100,
             vehicle_id: str | None = None, kind: str | None = None) -> list[Alert]:
        return self.alerts.list(pending_only=pending_only, limit=limit, vehicle_id=vehicle_id, kind=kind)

    def pending_count(self) -> int:
        return self.alerts.count_pending()

    def pending_by_vehicle(self) -> dict[str, int]:
        return self.alerts.pending_by_vehicle()

    def acknowledge(self, alert_id: int) -> bool:
        return self.alerts.acknowledge(alert_id, utcnow())

    def acknowledge_all(self, vehicle_id: str | None = None) -> int:
        return self.alerts.acknowledge_all(utcnow(), vehicle_id)

    def purge_old(self, retention_days: int) -> int:
        """Borra las alertas más antiguas que `retention_days` (0 o menos = conservar siempre)."""
        if retention_days <= 0:
            return 0
        return self.alerts.purge_before(utcnow() - timedelta(days=retention_days))
