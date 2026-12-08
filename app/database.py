"""
Acceso a SQLite y migraciones del esquema.

- `connect()` abre una conexión corta por operación (segura para hilos).
- `init_db()` aplica las migraciones pendientes al arrancar.

CÓMO CAMBIAR EL ESQUEMA SIN PERDER DATOS
  Nunca edites una migración ya aplicada. Agrega una NUEVA al final de
  `MIGRATIONS`. SQLite guarda la versión aplicada en `PRAGMA user_version`.
  Ejemplo: agregar una columna `heading`:
      MIGRATIONS.append("ALTER TABLE positions ADD COLUMN heading REAL;")

CÓMO MIGRAR A POSTGRESQL MÁS ADELANTE
  Solo `database.py` y los archivos de `repositories/` conocen SQL. El resto de
  la app habla con los repositorios, así que el cambio queda aislado ahí.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

MIGRATIONS: list[str] = [
    # --- v1: vehículos y posiciones ---
    """
    CREATE TABLE vehicles (
        id            TEXT PRIMARY KEY,           -- identificador que usa el firmware (ej. auto01)
        name          TEXT NOT NULL,
        plate         TEXT,
        api_key_hash  TEXT NOT NULL,              -- SHA-256 de la clave del dispositivo
        active        INTEGER NOT NULL DEFAULT 1,
        created_at    TEXT NOT NULL
    );

    CREATE TABLE positions (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        vehicle_id   TEXT NOT NULL REFERENCES vehicles(id), -- llave foranea (FK)
        lat          REAL NOT NULL,
        lon          REAL NOT NULL,
        speed_kmh    REAL NOT NULL DEFAULT 0,
        sats         INTEGER,
        hdop         REAL,
        recorded_at  TEXT NOT NULL,               -- hora del GPS (UTC)
        received_at  TEXT NOT NULL                -- hora en que llegó al servidor (UTC)
    );

    -- Acelera "última posición" y "recorrido entre fechas" de un vehículo.
    CREATE INDEX idx_positions_vehicle_time ON positions(vehicle_id, recorded_at);
    """,

# v2: configuración e historial de mantenimiento
    """
    CREATE TABLE maintenance_config (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
        retention_days INTEGER NOT NULL DEFAULT 30 CHECK (retention_days BETWEEN 1 AND 3650),
        interval_days INTEGER NOT NULL DEFAULT 7 CHECK (interval_days BETWEEN 1 AND 365),
        run_hour INTEGER NOT NULL DEFAULT 2 CHECK (run_hour BETWEEN 0 AND 23),
        run_minute INTEGER NOT NULL DEFAULT 0 CHECK (run_minute BETWEEN 0 AND 59),
        timezone TEXT NOT NULL DEFAULT 'America/Lima',
        next_run_at TEXT,
        updated_at TEXT NOT NULL
    );

    INSERT INTO maintenance_config
      (id, enabled, retention_days, interval_days, run_hour, run_minute,
       timezone, next_run_at, updated_at)
    VALUES (1, 0, 30, 7, 2, 0, 'America/Lima', NULL, '1970-01-01T00:00:00.000+00:00');

    CREATE TABLE maintenance_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        cutoff_at TEXT NOT NULL,
        deleted_count INTEGER NOT NULL DEFAULT 0,
        trigger TEXT NOT NULL,
        status TEXT NOT NULL,
        message TEXT
    );

    CREATE INDEX idx_maintenance_runs_started ON maintenance_runs(started_at DESC);
    """,


    # --- v3: lugares y geocercas ---
    """
    CREATE TABLE geofences (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
        lon REAL NOT NULL CHECK (lon BETWEEN -180 AND 180),
        radius_m REAL NOT NULL DEFAULT 100 CHECK (radius_m > 0),
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
        created_at TEXT NOT NULL
    );

    CREATE INDEX idx_geofences_active
    ON geofences(active);
    """,

    # --- v4: alcance de geocercas (toda la flota o vehículos específicos, N:M) ---
    """
    ALTER TABLE geofences ADD COLUMN scope TEXT NOT NULL DEFAULT 'all' CHECK (scope IN ('all', 'specific'));
    ALTER TABLE geofences ADD COLUMN color TEXT NOT NULL DEFAULT '#16a34a';

    CREATE TABLE geofence_vehicles (
        geofence_id INTEGER NOT NULL REFERENCES geofences(id) ON DELETE CASCADE,
        vehicle_id  TEXT NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
        assigned_at TEXT NOT NULL,
        PRIMARY KEY (geofence_id, vehicle_id)
    );

    CREATE INDEX idx_geofence_vehicles_vehicle ON geofence_vehicles(vehicle_id);
    """,

    # --- v5: alertas de geocercas (salida, entrada y permanencia) ---
    """
    ALTER TABLE geofences ADD COLUMN alert_on_enter INTEGER NOT NULL DEFAULT 0 CHECK (alert_on_enter IN (0, 1));
    ALTER TABLE geofences ADD COLUMN alert_on_exit  INTEGER NOT NULL DEFAULT 0 CHECK (alert_on_exit IN (0, 1));
    ALTER TABLE geofences ADD COLUMN dwell_minutes  INTEGER CHECK (dwell_minutes IS NULL OR dwell_minutes BETWEEN 1 AND 1440);

    -- Dónde está cada vehículo respecto a cada geocerca (para detectar el cambio dentro/fuera).
    CREATE TABLE geofence_presence (
        vehicle_id    TEXT    NOT NULL REFERENCES vehicles(id)   ON DELETE CASCADE,
        geofence_id   INTEGER NOT NULL REFERENCES geofences(id)  ON DELETE CASCADE,
        inside        INTEGER NOT NULL CHECK (inside IN (0, 1)),
        since         TEXT    NOT NULL,
        dwell_alerted INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (vehicle_id, geofence_id)
    );

    CREATE TABLE alerts (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        vehicle_id      TEXT    NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
        geofence_id     INTEGER REFERENCES geofences(id) ON DELETE SET NULL,
        geofence_name   TEXT    NOT NULL,
        kind            TEXT    NOT NULL CHECK (kind IN ('enter', 'exit', 'dwell')),
        message         TEXT    NOT NULL,
        lat             REAL,
        lon             REAL,
        occurred_at     TEXT    NOT NULL,
        acknowledged_at TEXT
    );

    CREATE INDEX idx_alerts_time    ON alerts(occurred_at DESC);
    CREATE INDEX idx_alerts_pending ON alerts(acknowledged_at);
    """,

    # --- v6: índices para consultas y limpiezas sobre tablas grandes ---
    """
    -- Limpieza (`recorded_at < corte`), análisis por fechas y calendario no filtran por vehículo.
    CREATE INDEX IF NOT EXISTS idx_positions_recorded ON positions(recorded_at);
    -- Alertas de UN vehículo, de la más reciente a la más antigua.
    CREATE INDEX IF NOT EXISTS idx_alerts_vehicle_time ON alerts(vehicle_id, occurred_at DESC);
    """,

    # --- v7: grupos de geocercas (Comisarías, Garajes, Zonas prohibidas...) ---
    """
    CREATE TABLE geofence_groups (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
        color      TEXT NOT NULL DEFAULT '#16a34a',
        created_at TEXT NOT NULL
    );

    -- Cada geocerca pertenece a lo sumo a UN grupo. Si se borra el grupo, la zona queda «sin grupo».
    ALTER TABLE geofences ADD COLUMN group_id INTEGER REFERENCES geofence_groups(id) ON DELETE SET NULL;
    CREATE INDEX idx_geofences_group ON geofences(group_id);
    """,
]


@contextmanager
def connect(db_path: str) -> Iterator[sqlite3.Connection]:
    """Abre una conexión, confirma (commit) al salir bien y revierte si hay error."""
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str) -> None:
    """Crea la carpeta/archivo si no existen y aplica las migraciones pendientes."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        # WAL permite leer mientras se escribe (el mapa consulta mientras llegan datos).
        conn.execute("PRAGMA journal_mode = WAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for number, script in enumerate(MIGRATIONS, start=1):
            if number > version:
                conn.executescript(script)
                conn.execute(f"PRAGMA user_version = {number}")
                conn.commit()
    finally:
        conn.close()
