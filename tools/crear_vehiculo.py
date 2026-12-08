"""
Registra un vehículo nuevo y muestra la clave que debes poner en SU firmware.

    python -m tools.crear_vehiculo auto01 "Camioneta blanca" --placa ABC-123
    python -m tools.crear_vehiculo auto02 "Moto" --api-key MiClaveLarga123   # clave propia (opcional)

La clave se muestra UNA sola vez (en la base de datos solo queda su hash).
Si la pierdes, crea el vehículo con otro id o actualiza el firmware con una clave nueva.
"""
import argparse
import sys

from app.container import build_container
from app.errors import VehicleAlreadyExists
from app.models.vehicle import VehicleCreate
from tools._common import load_env


def main() -> int:
    parser = argparse.ArgumentParser(description="Registrar un vehículo")
    parser.add_argument("id", help="identificador del GPS, ej. auto01 (letras, números, - y _)")
    parser.add_argument("nombre", help="nombre para mostrar en el mapa")
    parser.add_argument("--placa", default=None)
    parser.add_argument("--api-key", default=None, help="clave propia (mínimo 8 caracteres); si se omite se genera una")
    args = parser.parse_args()

    container = build_container(load_env())
    try:
        created = container.vehicles.register(
            VehicleCreate(id=args.id, name=args.nombre, plate=args.placa, api_key=args.api_key)
        )
    except VehicleAlreadyExists:
        print(f"Error: ya existe un vehículo con id '{args.id}'.", file=sys.stderr)
        return 1

    print(f"Vehículo creado: {created.id} ({created.name})")
    print("\nEn el firmware de ese GPS configura:")
    print(f'  const char* DEVICE_ID = "{created.id}";')
    print(f'  const char* API_KEY   = "{created.api_key}";')
    print("\nGuarda la clave ahora: no se podrá consultar después.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
