"""
Configuración central de la aplicación.

Todo lo que cambia entre tu PC, un servidor de pruebas y producción se lee de
VARIABLES DE ENTORNO (archivo `.env`). Así el código nunca contiene claves.

Para agregar un parámetro nuevo:
  1. Añade el campo a `Settings`.
  2. Léelo en `load_settings()`.
  3. Documéntalo en `.env.example`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Carpeta raíz del proyecto (la que contiene `app/`, `tools/`, `data/`...)
BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    # --- Base de datos ---
    db_path: str = str(BASE_DIR / "data" / "tracker.db")

    # --- Seguridad ---
    # Clave para crear vehículos por API (POST /api/vehicles). Vacía = API deshabilitada.
    admin_key: str = "admin"
    # Usuario/clave para ver el mapa y consultar la flota. Vacía = sin protección
    # (solo aceptable en tu red local; si expones el servidor con ngrok, ¡configúrala!).
    viewer_user: str = "admin"
    viewer_password: str = ""

    # --- Reglas de negocio ---
    # Segundos sin recibir datos para considerar un vehículo "sin conexión".
    offline_after_s: int = 60
    # Por debajo de esta velocidad se considera detenido (el GPS "tiembla" quieto).
    stationary_kmh: float = 2.0
    # HDOP mayor a este valor = posición poco fiable, se descarta.
    max_hdop: float = 10.0
    # Cuántos puntos de "estela" muestra el mapa por vehículo.
    trail_points: int = 60
    # Días que se conservan las alertas antes de borrarse solas (0 = conservarlas siempre).
    alerts_retention_days: int = 90

    # --- Mapa inicial (Tacna por defecto) ---
    map_center_lat: float = -18.0066
    map_center_lon: float = -70.2463
    map_zoom: int = 5


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def load_settings() -> Settings:
    """Lee las variables de entorno y devuelve la configuración."""
    d = Settings()
    return Settings(
        db_path=_env("DB_PATH", d.db_path),
        admin_key=_env("ADMIN_KEY", d.admin_key),
        viewer_user=_env("VIEWER_USER", d.viewer_user),
        viewer_password=_env("VIEWER_PASSWORD", d.viewer_password),
        offline_after_s=int(_env("OFFLINE_AFTER_S", str(d.offline_after_s))),
        stationary_kmh=float(_env("STATIONARY_KMH", str(d.stationary_kmh))),
        max_hdop=float(_env("MAX_HDOP", str(d.max_hdop))),
        trail_points=int(_env("TRAIL_POINTS", str(d.trail_points))),
        alerts_retention_days=int(_env("ALERTS_RETENTION_DAYS", str(d.alerts_retention_days))),
        map_center_lat=float(_env("MAP_CENTER_LAT", str(d.map_center_lat))),
        map_center_lon=float(_env("MAP_CENTER_LON", str(d.map_center_lon))),
        map_zoom=int(_env("MAP_ZOOM", str(d.map_zoom))),
    )
