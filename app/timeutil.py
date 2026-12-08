"""
Utilidades de fecha/hora. Regla de oro del proyecto: TODO se guarda en UTC.
La conversión a hora local (Lima, UTC-5) se hace solo al mostrarla en el navegador.
"""
from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    """datetime -> texto ISO UTC de formato fijo (se ordena bien como texto en SQLite)."""
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def from_iso(text: str) -> datetime:
    """Texto ISO (con 'Z' o '+00:00') -> datetime con zona UTC. Lanza ValueError si es inválido."""
    dt = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
