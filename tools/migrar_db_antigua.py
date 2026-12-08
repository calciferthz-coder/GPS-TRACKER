"""
Importa los datos de la versión anterior (tabla `posiciones` del primer main.py)
a la base de datos nueva. NO modifica el archivo antiguo (se abre en solo lectura).

    python -m tools.migrar_db_antigua --old /ruta/a/tracker.db

- Crea en la base nueva cada `device_id` antiguo como vehículo (con una clave nueva).
  Muestra las claves generadas; en el firmware actual debes usar la clave nueva de ese vehículo,
  o pasar `--api-key` para que todos los vehículos importados usen la misma clave que ya tienes.
- Se puede ejecutar varias veces: los puntos ya importados se omiten.
"""
import argparse
import sqlite3
import sys

from app.container import build_container
from app.database import connect
from app.models.position import Position
from app.models.vehicle import VehicleCreate
from app.repositories.position_repository import PositionRepository
from app.timeutil import from_iso, to_iso
from tools._common import load_env


def main() -> int:
    parser = argparse.ArgumentParser(description="Importar la base de datos antigua")
    parser.add_argument("--old", required=True, help="ruta al tracker.db antiguo")
    parser.add_argument("--api-key", default=None, help="clave a asignar a los vehículos que se creen")
    args = parser.parse_args()

    settings = load_env()
    container = build_container(settings)
    positions = PositionRepository(settings.db_path)

    try:
        old = sqlite3.connect(f"file:{args.old}?mode=ro", uri=True)
        old.row_factory = sqlite3.Row
        rows = old.execute("SELECT * FROM posiciones ORDER BY id").fetchall()
    except sqlite3.Error as err:
        print(f"No se pudo leer la base antigua: {err}", file=sys.stderr)
        return 1

    new_keys: dict[str, str] = {}
    imported = skipped = 0
    # Puntos que ya están en la base nueva (comparados con el mismo formato normalizado)
    with connect(settings.db_path) as conn:
        existing = {(row["vehicle_id"], row["received_at"])
                    for row in conn.execute("SELECT vehicle_id, received_at FROM positions")}

    for r in rows:
        vid = r["device_id"]
        if not container.vehicles.vehicles.exists(vid):
            created = container.vehicles.register(VehicleCreate(id=vid, name=vid, api_key=args.api_key))
            new_keys[vid] = created.api_key

        received = from_iso(r["ts_servidor"])
        if (vid, to_iso(received)) in existing:
            skipped += 1
            continue
        try:
            recorded = from_iso(r["ts_gps"]) if r["ts_gps"] else received
        except ValueError:
            recorded = received
        speed = r["kmh"] or 0.0
        positions.add(Position(
            vehicle_id=vid, lat=r["lat"], lon=r["lon"],
            speed_kmh=0.0 if speed < settings.stationary_kmh else speed,
            sats=r["sats"], hdop=r["hdop"], recorded_at=recorded, received_at=received,
        ))
        imported += 1

    print(f"Importados: {imported} | Omitidos (ya existían): {skipped}")
    for vid, key in new_keys.items():
        print(f"Vehículo creado '{vid}' -> API_KEY = {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
