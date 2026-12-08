"""SQL de configuración e historial de mantenimiento."""
from __future__ import annotations

import sqlite3
from datetime import datetime

from app.database import connect
from app.timeutil import to_iso


class MaintenanceRepository:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def get_config(self) -> dict:
        with connect(self.db_path) as conn:
            row = conn.execute("SELECT * FROM maintenance_config WHERE id = 1").fetchone()
        return dict(row)

    def save_config(self, *, enabled: bool, retention_days: int, interval_days: int,
                    run_hour: int, run_minute: int, next_run_at: datetime | None,
                    updated_at: datetime) -> dict:
        with connect(self.db_path) as conn:
            conn.execute(
                """UPDATE maintenance_config
                   SET enabled=?, retention_days=?, interval_days=?, run_hour=?,
                       run_minute=?, timezone='America/Lima', next_run_at=?, updated_at=?
                   WHERE id=1""",
                (int(enabled), retention_days, interval_days, run_hour, run_minute,
                 to_iso(next_run_at) if next_run_at else None, to_iso(updated_at)),
            )
            row = conn.execute("SELECT * FROM maintenance_config WHERE id=1").fetchone()
        return dict(row)

    def claim_due_run(self, now: datetime, cutoff: datetime, next_run_at: datetime) -> int | None:
        """Reclama atómicamente una ejecución vencida. Devuelve el ID de ejecución."""
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM maintenance_config WHERE id=1 AND enabled=1 AND next_run_at IS NOT NULL AND next_run_at <= ?",
                (to_iso(now),),
            ).fetchone()
            if row is None:
                conn.commit()
                return None
            cur = conn.execute(
                """INSERT INTO maintenance_runs
                   (started_at, cutoff_at, trigger, status, message)
                   VALUES (?, ?, 'automatico', 'running', 'Ejecución automática')""",
                (to_iso(now), to_iso(cutoff)),
            )
            run_id = int(cur.lastrowid)
            conn.execute(
                "UPDATE maintenance_config SET next_run_at=?, updated_at=? WHERE id=1",
                (to_iso(next_run_at), to_iso(now)),
            )
            conn.commit()
            return run_id
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_manual_run(self, now: datetime, cutoff: datetime) -> int:
        with connect(self.db_path) as conn:
            cur = conn.execute(
                """INSERT INTO maintenance_runs
                   (started_at, cutoff_at, trigger, status, message)
                   VALUES (?, ?, 'manual', 'running', 'Ejecución manual')""",
                (to_iso(now), to_iso(cutoff)),
            )
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, finished_at: datetime, deleted_count: int,
                   status: str = "success", message: str | None = None) -> None:
        with connect(self.db_path) as conn:
            conn.execute(
                """UPDATE maintenance_runs
                   SET finished_at=?, deleted_count=?, status=?, message=?
                   WHERE id=?""",
                (to_iso(finished_at), deleted_count, status, message, run_id),
            )

    def list_runs(self, limit: int = 50) -> list[dict]:
        with connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM maintenance_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]
