"""Repositorio de alertas y de presencia (quién está dentro de qué geocerca): único lugar con SQL de estas tablas."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from app.database import connect
from app.models.alert import Alert
from app.timeutil import from_iso, to_iso


@dataclass
class Presence:
    inside: bool
    since: datetime          # desde cuándo está dentro (o fuera)
    dwell_alerted: bool = False


def _row_to_alert(row: sqlite3.Row) -> Alert:
    return Alert(
        id=row["id"],
        vehicle_id=row["vehicle_id"],
        vehicle_name=row["vehicle_name"],
        geofence_id=row["geofence_id"],
        geofence_name=row["geofence_name"],
        kind=row["kind"],
        message=row["message"],
        lat=row["lat"],
        lon=row["lon"],
        occurred_at=from_iso(row["occurred_at"]),
        acknowledged_at=from_iso(row["acknowledged_at"]) if row["acknowledged_at"] else None,
    )


class AlertRepository:
    def __init__(self, db_path: str):
        self.db_path = db_path

    # ---------- alertas ----------
    def add(self, alert: Alert) -> Alert:
        with connect(self.db_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO alerts
                    (vehicle_id, geofence_id, geofence_name, kind, message, lat, lon, occurred_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (alert.vehicle_id, alert.geofence_id, alert.geofence_name, alert.kind,
                 alert.message, alert.lat, alert.lon, to_iso(alert.occurred_at)),
            )
        return alert.model_copy(update={"id": cursor.lastrowid})

    def list(self, pending_only: bool = True, limit: int = 100,
             vehicle_id: str | None = None, kind: str | None = None) -> list[Alert]:
        where: list[str] = []
        params: list[object] = []
        if pending_only:
            where.append("a.acknowledged_at IS NULL")
        if vehicle_id:
            where.append("a.vehicle_id = ?")
            params.append(vehicle_id)
        if kind:
            where.append("a.kind = ?")
            params.append(kind)
        sql = ("SELECT a.*, v.name AS vehicle_name FROM alerts a "
               "LEFT JOIN vehicles v ON v.id = a.vehicle_id")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY a.occurred_at DESC, a.id DESC LIMIT ?"
        params.append(limit)
        with connect(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_alert(r) for r in rows]

    def count_pending(self) -> int:
        with connect(self.db_path) as conn:
            return conn.execute("SELECT COUNT(*) FROM alerts WHERE acknowledged_at IS NULL").fetchone()[0]

    def pending_by_vehicle(self) -> dict[str, int]:
        with connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT vehicle_id, COUNT(*) AS n FROM alerts WHERE acknowledged_at IS NULL GROUP BY vehicle_id"
            ).fetchall()
        return {r["vehicle_id"]: r["n"] for r in rows}

    def acknowledge(self, alert_id: int, at: datetime) -> bool:
        """Marca como vista. Devuelve False solo si la alerta no existe (repetirlo no es error)."""
        with connect(self.db_path) as conn:
            conn.execute("UPDATE alerts SET acknowledged_at = ? WHERE id = ? AND acknowledged_at IS NULL",
                         (to_iso(at), alert_id))
            return conn.execute("SELECT 1 FROM alerts WHERE id = ?", (alert_id,)).fetchone() is not None

    def acknowledge_all(self, at: datetime, vehicle_id: str | None = None) -> int:
        sql, params = "UPDATE alerts SET acknowledged_at = ? WHERE acknowledged_at IS NULL", [to_iso(at)]
        if vehicle_id:
            sql += " AND vehicle_id = ?"
            params.append(vehicle_id)
        with connect(self.db_path) as conn:
            return conn.execute(sql, params).rowcount

    def purge_before(self, cutoff: datetime) -> int:
        """Borra las alertas anteriores al corte (vistas o no). Devuelve cuántas eliminó."""
        with connect(self.db_path) as conn:
            return conn.execute("DELETE FROM alerts WHERE occurred_at < ?", (to_iso(cutoff),)).rowcount

    # ---------- presencia ----------
    def get_presence(self, vehicle_id: str) -> dict[int, Presence]:
        with connect(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM geofence_presence WHERE vehicle_id = ?", (vehicle_id,)).fetchall()
        return {r["geofence_id"]: Presence(bool(r["inside"]), from_iso(r["since"]), bool(r["dwell_alerted"])) for r in rows}

    def save_presence(self, vehicle_id: str, geofence_id: int, p: Presence) -> None:
        with connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO geofence_presence (vehicle_id, geofence_id, inside, since, dwell_alerted)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(vehicle_id, geofence_id)
                DO UPDATE SET inside = excluded.inside, since = excluded.since, dwell_alerted = excluded.dwell_alerted
                """,
                (vehicle_id, geofence_id, int(p.inside), to_iso(p.since), int(p.dwell_alerted)),
            )

    def delete_presence(self, vehicle_id: str, geofence_ids: list[int]) -> None:
        if not geofence_ids:
            return
        marks = ",".join("?" for _ in geofence_ids)
        with connect(self.db_path) as conn:
            conn.execute(f"DELETE FROM geofence_presence WHERE vehicle_id = ? AND geofence_id IN ({marks})",
                         [vehicle_id, *geofence_ids])

    def claim_dwell(self, vehicle_id: str, geofence_id: int) -> bool:
        """Marca la alerta de permanencia como emitida. True solo para el primero que la reclama
        (así el barrido periódico y la llegada de un punto GPS nunca la duplican)."""
        with connect(self.db_path) as conn:
            cursor = conn.execute(
                "UPDATE geofence_presence SET dwell_alerted = 1 "
                "WHERE vehicle_id = ? AND geofence_id = ? AND inside = 1 AND dwell_alerted = 0",
                (vehicle_id, geofence_id),
            )
        return cursor.rowcount > 0

    def dwell_candidates(self) -> list[sqlite3.Row]:
        """Vehículos dentro de una zona con regla de permanencia que aún no han sido avisados."""
        with connect(self.db_path) as conn:
            return conn.execute(
                """
                SELECT p.vehicle_id, v.name AS vehicle_name, p.geofence_id, p.since,
                       g.name AS geofence_name, g.lat, g.lon, g.dwell_minutes
                FROM geofence_presence p
                JOIN geofences g ON g.id = p.geofence_id
                JOIN vehicles  v ON v.id = p.vehicle_id
                WHERE p.inside = 1 AND p.dwell_alerted = 0
                  AND g.active = 1 AND g.dwell_minutes IS NOT NULL AND v.active = 1
                  AND (g.scope = 'all' OR EXISTS (
                        SELECT 1 FROM geofence_vehicles gv
                        WHERE gv.geofence_id = g.id AND gv.vehicle_id = p.vehicle_id))
                """
            ).fetchall()
