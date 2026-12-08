"""Reglas de negocio de retención, ejecución manual y programación automática."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.repositories.maintenance_repository import MaintenanceRepository
from app.repositories.position_repository import PositionRepository
from app.timeutil import from_iso, utcnow

LIMA = ZoneInfo("America/Lima")


class MaintenanceService:
    def __init__(self, repo: MaintenanceRepository, positions: PositionRepository):
        self.repo = repo
        self.positions = positions

    def config(self) -> dict:
        return self.repo.get_config()

    @staticmethod
    def _next_occurrence(now: datetime, interval_days: int, hour: int, minute: int) -> datetime:
        local_now = now.astimezone(LIMA)
        candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= local_now:
            candidate += timedelta(days=interval_days)
        return candidate.astimezone(now.tzinfo)

    def save_config(self, data) -> dict:
        now = utcnow()
        next_run = self._next_occurrence(
            now, data.interval_days, data.run_hour, data.run_minute
        ) if data.enabled else None
        return self.repo.save_config(
            enabled=data.enabled,
            retention_days=data.retention_days,
            interval_days=data.interval_days,
            run_hour=data.run_hour,
            run_minute=data.run_minute,
            next_run_at=next_run,
            updated_at=now,
        )

    def preview(self, retention_days: int | None = None) -> dict:
        cfg = self.config()

        days = (
            int(retention_days)
            if retention_days is not None
            else int(cfg["retention_days"])
        )

        if not 1 <= days <= 3650:
            raise ValueError("retention_days debe estar entre 1 y 3650")

        now = utcnow()
        cutoff = now - timedelta(days=days)

        return {
            "cutoff_at": cutoff,
            "retention_days": days,
            "removable_records": self.positions.count_old_removable(cutoff),
        }


    def _execute(self, run_id: int, cutoff: datetime) -> dict:
        try:
            deleted = self.positions.delete_old_preserving_latest(cutoff)
            self.repo.finish_run(run_id, utcnow(), deleted, "success", "Limpieza completada")
            return {"run_id": run_id, "deleted_count": deleted, "status": "success"}
        except Exception as exc:
            self.repo.finish_run(run_id, utcnow(), 0, "error", str(exc)[:500])
            raise

    def run_manual(self, retention_days: int | None = None) -> dict:
        """
        Ejecuta una limpieza manual.

        Si recibe retention_days, utiliza ese valor sin modificar
        la configuración guardada.
        """
        now = utcnow()
        cfg = self.config()

        days = (
            int(retention_days)
            if retention_days is not None
            else int(cfg["retention_days"])
        )

        if not 1 <= days <= 3650:
            raise ValueError("retention_days debe estar entre 1 y 3650")

        cutoff = now - timedelta(days=days)

        run_id = self.repo.create_manual_run(now, cutoff)

        return self._execute(run_id, cutoff)

    def run_if_due(self) -> dict | None:
        now = utcnow()
        cfg = self.config()
        if not cfg["enabled"] or not cfg["next_run_at"]:
            return None
        due = from_iso(cfg["next_run_at"])
        if due > now:
            return None
        next_run = self._next_occurrence(
            now, int(cfg["interval_days"]), int(cfg["run_hour"]), int(cfg["run_minute"])
        )
        cutoff = now - timedelta(days=int(cfg["retention_days"]))
        run_id = self.repo.claim_due_run(now, cutoff, next_run)
        if run_id is None:
            return None
        return self._execute(run_id, cutoff)

    def runs(self, limit: int = 50) -> list[dict]:
        return self.repo.list_runs(limit)
