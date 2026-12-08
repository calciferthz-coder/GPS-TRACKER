"""Repositorio de grupos de geocercas: único lugar con SQL sobre geofence_groups."""
from __future__ import annotations

import sqlite3
from datetime import datetime

from app.database import connect
from app.errors import GeofenceGroupAlreadyExists
from app.models.geofence_group import GeofenceGroup
from app.timeutil import from_iso, to_iso

_SELECT = """
    SELECT gr.*, COUNT(g.id) AS zone_count
    FROM geofence_groups gr
    LEFT JOIN geofences g ON g.group_id = gr.id
"""


def _row(row: sqlite3.Row) -> GeofenceGroup:
    return GeofenceGroup(
        id=row["id"], name=row["name"], color=row["color"],
        created_at=from_iso(row["created_at"]), zone_count=row["zone_count"],
    )


class GeofenceGroupRepository:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def add(self, name: str, color: str, created_at: datetime) -> GeofenceGroup:
        try:
            with connect(self.db_path) as conn:
                cursor = conn.execute(
                    "INSERT INTO geofence_groups (name, color, created_at) VALUES (?, ?, ?)",
                    (name, color, to_iso(created_at)),
                )
        except sqlite3.IntegrityError as exc:       # nombre repetido (índice UNIQUE sin distinguir mayúsculas)
            raise GeofenceGroupAlreadyExists(f"Ya existe un grupo llamado «{name}»") from exc
        return GeofenceGroup(id=cursor.lastrowid, name=name, color=color, created_at=created_at)

    def get(self, group_id: int) -> GeofenceGroup | None:
        with connect(self.db_path) as conn:
            row = conn.execute(_SELECT + " WHERE gr.id = ? GROUP BY gr.id", (group_id,)).fetchone()
        return _row(row) if row else None

    def get_by_name(self, name: str) -> GeofenceGroup | None:
        with connect(self.db_path) as conn:
            row = conn.execute(_SELECT + " WHERE gr.name = ? COLLATE NOCASE GROUP BY gr.id", (name,)).fetchone()
        return _row(row) if row else None

    def exists(self, group_id: int) -> bool:
        with connect(self.db_path) as conn:
            return conn.execute("SELECT 1 FROM geofence_groups WHERE id = ?", (group_id,)).fetchone() is not None

    def list(self) -> list[GeofenceGroup]:
        with connect(self.db_path) as conn:
            rows = conn.execute(_SELECT + " GROUP BY gr.id ORDER BY gr.name COLLATE NOCASE").fetchall()
        return [_row(r) for r in rows]

    def update(self, group_id: int, name: str, color: str) -> bool:
        try:
            with connect(self.db_path) as conn:
                cursor = conn.execute("UPDATE geofence_groups SET name = ?, color = ? WHERE id = ?",
                                      (name, color, group_id))
        except sqlite3.IntegrityError as exc:
            raise GeofenceGroupAlreadyExists(f"Ya existe un grupo llamado «{name}»") from exc
        return cursor.rowcount > 0

    def delete(self, group_id: int) -> bool:
        """Borra el grupo. Sus geocercas NO se eliminan: quedan «sin grupo» (ON DELETE SET NULL)."""
        with connect(self.db_path) as conn:
            return conn.execute("DELETE FROM geofence_groups WHERE id = ?", (group_id,)).rowcount > 0
