"""Repositorio de geocercas: único lugar que ejecuta SQL sobre geofences y geofence_vehicles."""
from __future__ import annotations

import sqlite3
from datetime import datetime

from app.database import connect
from app.models.geofence import Geofence, GeofenceScope
from app.timeutil import from_iso, to_iso


def _row_to_geofence(row: sqlite3.Row, vehicle_ids: list[str]) -> Geofence:
    return Geofence(
        id=row["id"],
        name=row["name"],
        lat=row["lat"],
        lon=row["lon"],
        radius_m=row["radius_m"],
        active=bool(row["active"]),
        scope=row["scope"],
        color=row["color"] or "#16a34a",
        vehicle_ids=vehicle_ids,
        alert_on_enter=bool(row["alert_on_enter"]),
        alert_on_exit=bool(row["alert_on_exit"]),
        dwell_minutes=row["dwell_minutes"],
        group_id=row["group_id"],
        created_at=from_iso(row["created_at"]),
    )


class GeofenceRepository:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def _fetch_assignments(self, conn: sqlite3.Connection, geofence_ids: list[int]) -> dict[int, list[str]]:
        if not geofence_ids:
            return {}
        placeholders = ",".join("?" for _ in geofence_ids)
        rows = conn.execute(
            f"""
            SELECT geofence_id, vehicle_id
            FROM geofence_vehicles
            WHERE geofence_id IN ({placeholders})
            ORDER BY vehicle_id
            """,
            geofence_ids,
        ).fetchall()
        mapping: dict[int, list[str]] = {gid: [] for gid in geofence_ids}
        for row in rows:
            mapping[row["geofence_id"]].append(row["vehicle_id"])
        return mapping

    def _sync_vehicles(
        self,
        conn: sqlite3.Connection,
        geofence_id: int,
        scope: GeofenceScope,
        vehicle_ids: list[str],
        assigned_at_iso: str,
    ) -> None:
        conn.execute("DELETE FROM geofence_vehicles WHERE geofence_id = ?", (geofence_id,))
        if scope == "specific" and vehicle_ids:
            conn.executemany(
                """
                INSERT INTO geofence_vehicles (geofence_id, vehicle_id, assigned_at)
                VALUES (?, ?, ?)
                """,
                [(geofence_id, vid, assigned_at_iso) for vid in vehicle_ids],
            )

    def add(
        self,
        name: str,
        lat: float,
        lon: float,
        radius_m: float,
        created_at: datetime,
        scope: GeofenceScope = "all",
        color: str = "#16a34a",
        vehicle_ids: list[str] | None = None,
        alert_on_enter: bool = False,
        alert_on_exit: bool = False,
        dwell_minutes: int | None = None,
        group_id: int | None = None,
    ) -> Geofence:
        v_ids = list(vehicle_ids or []) if scope == "specific" else []
        created_iso = to_iso(created_at)
        with connect(self.db_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO geofences
                    (name, lat, lon, radius_m, active, scope, color, created_at,
                     alert_on_enter, alert_on_exit, dwell_minutes, group_id)
                VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
                """,
                (name, lat, lon, radius_m, scope, color, created_iso,
                 int(alert_on_enter), int(alert_on_exit), dwell_minutes, group_id),
            )
            geofence_id = cursor.lastrowid
            self._sync_vehicles(conn, geofence_id, scope, v_ids, created_iso)

        return Geofence(
            id=geofence_id,
            name=name,
            lat=lat,
            lon=lon,
            radius_m=radius_m,
            active=True,
            scope=scope,
            color=color,
            vehicle_ids=v_ids,
            alert_on_enter=alert_on_enter,
            alert_on_exit=alert_on_exit,
            dwell_minutes=dwell_minutes,
            group_id=group_id,
            created_at=created_at,
        )

    def get(self, geofence_id: int) -> Geofence | None:
        with connect(self.db_path) as conn:
            row = conn.execute("SELECT * FROM geofences WHERE id = ?", (geofence_id,)).fetchone()
            if not row:
                return None
            assignments = self._fetch_assignments(conn, [geofence_id])
        return _row_to_geofence(row, assignments.get(geofence_id, []))

    def list(self, only_active: bool = True, vehicle_id: str | None = None) -> list[Geofence]:
        conditions: list[str] = []
        params: list[object] = []

        if only_active:
            conditions.append("g.active = 1")

        if vehicle_id is not None:
            conditions.append(
                "(g.scope = 'all' OR EXISTS ("
                "SELECT 1 FROM geofence_vehicles gv "
                "WHERE gv.geofence_id = g.id AND gv.vehicle_id = ?"
                "))"
            )
            params.append(vehicle_id)

        sql = "SELECT g.* FROM geofences g"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY g.name COLLATE NOCASE"

        with connect(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
            ids = [row["id"] for row in rows]
            assignments = self._fetch_assignments(conn, ids)

        return [_row_to_geofence(row, assignments.get(row["id"], [])) for row in rows]

    def update(
        self,
        geofence_id: int,
        name: str,
        lat: float,
        lon: float,
        radius_m: float,
        scope: GeofenceScope,
        color: str,
        vehicle_ids: list[str],
        updated_at: datetime,
        alert_on_enter: bool = False,
        alert_on_exit: bool = False,
        dwell_minutes: int | None = None,
        group_id: int | None = None,
    ) -> bool:
        v_ids = list(vehicle_ids) if scope == "specific" else []
        with connect(self.db_path) as conn:
            cursor = conn.execute(
                """
                UPDATE geofences
                SET name = ?, lat = ?, lon = ?, radius_m = ?, scope = ?, color = ?,
                    alert_on_enter = ?, alert_on_exit = ?, dwell_minutes = ?, group_id = ?
                WHERE id = ?
                """,
                (name, lat, lon, radius_m, scope, color,
                 int(alert_on_enter), int(alert_on_exit), dwell_minutes, group_id, geofence_id),
            )
            if cursor.rowcount == 0:
                return False
            # Si cambió el centro, el radio o las reglas, el estado dentro/fuera anterior ya no vale:
            # se reinicia para no generar avisos falsos.
            conn.execute("DELETE FROM geofence_presence WHERE geofence_id = ?", (geofence_id,))
            self._sync_vehicles(conn, geofence_id, scope, v_ids, to_iso(updated_at))
        return True

    def set_active(self, geofence_id: int, active: bool) -> bool:
        with connect(self.db_path) as conn:
            cursor = conn.execute(
                "UPDATE geofences SET active = ? WHERE id = ?",
                (1 if active else 0, geofence_id),
            )
        return cursor.rowcount > 0

    def delete(self, geofence_id: int) -> bool:
        with connect(self.db_path) as conn:
            cursor = conn.execute("DELETE FROM geofences WHERE id = ?", (geofence_id,))
        return cursor.rowcount > 0