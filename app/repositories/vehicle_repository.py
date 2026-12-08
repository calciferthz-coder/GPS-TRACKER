"""
REPOSITORIO de vehículos: único lugar que escribe SQL sobre la tabla `vehicles`.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

from app.database import connect
from app.models.vehicle import Vehicle
from app.timeutil import from_iso, to_iso


def _row_to_vehicle(row: sqlite3.Row) -> Vehicle:
    return Vehicle(
        id=row["id"],
        name=row["name"],
        plate=row["plate"],
        active=bool(row["active"]),
        created_at=from_iso(row["created_at"]),
    )


class VehicleRepository:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def add(self, vehicle_id: str, name: str, plate: str | None,
            api_key_hash: str, created_at: datetime) -> Vehicle:
        with connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO vehicles (id, name, plate, api_key_hash, active, created_at) "
                "VALUES (?, ?, ?, ?, 1, ?)",
                (vehicle_id, name, plate, api_key_hash, to_iso(created_at)),
            )
        return Vehicle(id=vehicle_id, name=name, plate=plate, active=True, created_at=created_at)

    def exists(self, vehicle_id: str) -> bool:
        with connect(self.db_path) as conn:
            row = conn.execute("SELECT 1 FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        return row is not None

    def get(self, vehicle_id: str) -> Vehicle | None:
        with connect(self.db_path) as conn:
            row = conn.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        return _row_to_vehicle(row) if row else None

    def get_with_key_hash(self, vehicle_id: str) -> tuple[Vehicle, str] | None:
        """Para autenticar dispositivos. El hash NUNCA sale de la capa de servicios."""
        with connect(self.db_path) as conn:
            row = conn.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        return (_row_to_vehicle(row), row["api_key_hash"]) if row else None

    def list(self, only_active: bool = True) -> list[Vehicle]:
        sql = "SELECT * FROM vehicles"
        if only_active:
            sql += " WHERE active = 1"
        sql += " ORDER BY name COLLATE NOCASE"
        with connect(self.db_path) as conn:
            rows = conn.execute(sql).fetchall()
        return [_row_to_vehicle(r) for r in rows]

    def update_name(self, vehicle_id: str, name: str) -> bool:
        with connect(self.db_path) as conn:
            cursor = conn.execute(
                """
                UPDATE vehicles
                SET name = ?
                WHERE id = ?
                """,
                (name, vehicle_id),
            )
        return cursor.rowcount > 0