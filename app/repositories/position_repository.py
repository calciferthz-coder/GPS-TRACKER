"""
REPOSITORIO de posiciones: único lugar que escribe SQL sobre la tabla `positions`.
"""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime

from app.database import connect
from app.models.position import Position
from app.timeutil import from_iso, to_iso
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

def _row_to_position(row: sqlite3.Row) -> Position:
    return Position(
        id=row["id"],
        vehicle_id=row["vehicle_id"],
        lat=row["lat"],
        lon=row["lon"],
        speed_kmh=row["speed_kmh"],
        sats=row["sats"],
        hdop=row["hdop"],
        recorded_at=from_iso(row["recorded_at"]),
        received_at=from_iso(row["received_at"]),
    )


class PositionRepository:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def add(self, p: Position) -> Position:
        with connect(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO positions "
                "(vehicle_id, lat, lon, speed_kmh, sats, hdop, recorded_at, received_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (p.vehicle_id, p.lat, p.lon, p.speed_kmh, p.sats, p.hdop,
                 to_iso(p.recorded_at), to_iso(p.received_at)),
            )
            new_id = cur.lastrowid
        return p.model_copy(update={"id": new_id})

    def latest_per_vehicle(self) -> dict[str, Position]:
        """Última posición (por hora del GPS) de cada vehículo activo, en una sola consulta."""
        sql = """
            SELECT p.* FROM vehicles v
            JOIN positions p ON p.id = (
                SELECT id FROM positions
                WHERE vehicle_id = v.id
                ORDER BY recorded_at DESC, id DESC
                LIMIT 1
            )
            WHERE v.active = 1
        """
        with connect(self.db_path) as conn:
            rows = conn.execute(sql).fetchall()
        return {r["vehicle_id"]: _row_to_position(r) for r in rows}

    def track(self, vehicle_id: str, since: datetime | None = None,
              until: datetime | None = None, limit: int = 500) -> list[Position]:
        """
        Recorrido de un vehículo, en orden cronológico.
        Si hay más de `limit` puntos devuelve los MÁS RECIENTES.
        """
        sql = "SELECT * FROM positions WHERE vehicle_id = ?"
        args: list = [vehicle_id]
        if since is not None:
            sql += " AND recorded_at >= ?"
            args.append(to_iso(since))
        if until is not None:
            sql += " AND recorded_at <= ?"
            args.append(to_iso(until))
        sql += " ORDER BY recorded_at DESC, id DESC LIMIT ?"
        args.append(limit)
        with connect(self.db_path) as conn:
            rows = conn.execute(sql, args).fetchall()
        return [_row_to_position(r) for r in reversed(rows)]

    def activity_days(self, vehicle_id: str, year: int, month: int) -> list[dict]:
        """
        Días del mes con posiciones, según la hora de Lima.

        Se agrupa en SQL (antes se traía cada punto del mes a memoria: cientos de miles de filas).
        Lima no usa horario de verano, así que su desfase es siempre UTC-5.
        """
        lima = ZoneInfo("America/Lima")
        local_start = datetime(year, month, 1, tzinfo=lima)
        local_end = (datetime(year + 1, 1, 1, tzinfo=lima) if month == 12
                     else datetime(year, month + 1, 1, tzinfo=lima))
        sql = """
            SELECT date(substr(recorded_at, 1, 19), '-5 hours') AS day, COUNT(*) AS points
            FROM positions
            WHERE vehicle_id = ? AND recorded_at >= ? AND recorded_at < ?
            GROUP BY day
            ORDER BY day
        """
        with connect(self.db_path) as conn:
            rows = conn.execute(sql, (
                vehicle_id,
                to_iso(local_start.astimezone(timezone.utc)),
                to_iso(local_end.astimezone(timezone.utc)),
            )).fetchall()
        return [{"date": r["day"], "points": r["points"]} for r in rows]

    def count_old_removable(self, cutoff: datetime) -> int:
        cutoff_text = to_iso(cutoff)
        sql = """
            SELECT COUNT(*) FROM positions AS old
            WHERE old.recorded_at < ?
              AND EXISTS (
                SELECT 1 FROM positions AS newer
                WHERE newer.vehicle_id = old.vehicle_id
                  AND (newer.recorded_at > old.recorded_at
                       OR (newer.recorded_at = old.recorded_at AND newer.id > old.id))
              )
        """
        with connect(self.db_path) as conn:
            return int(conn.execute(sql, (cutoff_text,)).fetchone()[0])

    def delete_old_preserving_latest(self, cutoff: datetime, batch_size: int = 5000) -> int:
        """
        Elimina posiciones anteriores al corte, excepto la última por vehículo.

        Se borra por LOTES con una transacción corta cada uno: un solo DELETE gigante bloquea la
        base de datos y los GPS no podrían guardar posiciones mientras dura la limpieza.
        """
        sql = """
            DELETE FROM positions WHERE id IN (
                SELECT old.id FROM positions AS old
                WHERE old.recorded_at < ?
                  AND EXISTS (
                    SELECT 1 FROM positions AS newer
                    WHERE newer.vehicle_id = old.vehicle_id
                      AND (newer.recorded_at > old.recorded_at
                           OR (newer.recorded_at = old.recorded_at AND newer.id > old.id))
                  )
                LIMIT ?
            )
        """
        cutoff_text = to_iso(cutoff)
        total = 0
        while True:
            with connect(self.db_path) as conn:
                deleted = max(conn.execute(sql, (cutoff_text, batch_size)).rowcount, 0)
            total += deleted
            if deleted < batch_size:
                return total
            time.sleep(0.05)  # deja pasar a las escrituras de los GPS entre lote y lote


    def track_for_analysis(
        self,
        vehicle_id: str,
        since: datetime,
        until: datetime,
    ) -> list[Position]:
        """
        Recupera todas las posiciones de un vehículo dentro del período,
        sin límite de puntos y en orden cronológico.
        Se utiliza para el análisis de visitas a geocercas.
        """
        sql = """
            SELECT *
            FROM positions
            WHERE vehicle_id = ?
              AND recorded_at >= ?
              AND recorded_at <= ?
            ORDER BY recorded_at ASC, id ASC
        """

        with connect(self.db_path) as conn:
            rows = conn.execute(
                sql,
                (
                    vehicle_id,
                    to_iso(since),
                    to_iso(until),
                ),
            ).fetchall()

        return [_row_to_position(row) for row in rows]

    def track_for_analysis_all(
        self,
        since: datetime,
        until: datetime,
    ) -> list[Position]:
        """
        Recupera las posiciones de todos los vehículos dentro del período,
        sin límite de puntos y en orden cronológico.
        """
        sql = """
            SELECT *
            FROM positions
            WHERE recorded_at >= ?
              AND recorded_at <= ?
            ORDER BY vehicle_id ASC, recorded_at ASC, id ASC
        """

        with connect(self.db_path) as conn:
            rows = conn.execute(
                sql,
                (to_iso(since), to_iso(until)),
            ).fetchall()

        return [_row_to_position(row) for row in rows]