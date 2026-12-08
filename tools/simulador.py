"""
Simulador de flota: envía posiciones falsas al servidor para probar el mapa SIN salir a la calle
(y sin necesidad de tener los GPS conectados). Solo usa la librería estándar de Python.

    python -m tools.simulador --url http://localhost:8000 \
        --vehiculo auto01:CLAVE1 --vehiculo auto02:CLAVE2 --intervalo 2

Cada vehículo recorre una elipse distinta alrededor del centro del mapa.
Detener con Ctrl+C.
"""
import argparse
import json
import math
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

CENTER = (-18.0066, -70.2463)  # Tacna


def post(url: str, api_key: str, body: dict) -> int:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-API-Key": api_key},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status
    except urllib.error.HTTPError as err:
        return err.code
    except urllib.error.URLError:
        return -1


def meters_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    dlat = (b[0] - a[0]) * 111_320
    dlon = (b[1] - a[1]) * 111_320 * math.cos(math.radians(a[0]))
    return math.hypot(dlat, dlon)


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulador de flota GPS")
    parser.add_argument("--url", default="http://localhost:8000", help="URL base del servidor")
    parser.add_argument("--vehiculo", action="append", required=True, metavar="ID:CLAVE",
                        help="vehículo a simular (se puede repetir)")
    parser.add_argument("--intervalo", type=float, default=2.0, help="segundos entre envíos")
    parser.add_argument("--velocidad", type=float, default=40.0, help="km/h aproximados")
    args = parser.parse_args()

    fleet = []
    for i, spec in enumerate(args.vehiculo):
        vid, _, key = spec.partition(":")
        fleet.append({
            "id": vid, "key": key, "phase": i * 2.1,
            "r_lat": 0.012 + i * 0.004, "r_lon": 0.016 + i * 0.005, "last": None,
        })

    endpoint = args.url.rstrip("/") + "/api/posicion"
    meters_per_step = args.velocidad / 3.6 * args.intervalo
    print(f"Simulando {len(fleet)} vehículo(s) hacia {endpoint}  (Ctrl+C para detener)")

    step = 0
    try:
        while True:
            for v in fleet:
                # Avance angular aproximado para recorrer `meters_per_step` por envío
                radius_m = v["r_lat"] * 111_320
                t = v["phase"] + step * meters_per_step / radius_m
                lat = CENTER[0] + v["r_lat"] * math.sin(t)
                lon = CENTER[1] + v["r_lon"] * math.cos(t)
                kmh = 0.0
                if v["last"]:
                    kmh = meters_between(v["last"], (lat, lon)) / args.intervalo * 3.6
                v["last"] = (lat, lon)

                body = {
                    "id": v["id"], "lat": round(lat, 6), "lon": round(lon, 6),
                    "kmh": round(kmh, 1), "sats": 9, "hdop": 1.0,
                    "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
                status = post(endpoint, v["key"], body)
                print(f"{v['id']}: {body['lat']:.6f}, {body['lon']:.6f}  {body['kmh']:5.1f} km/h -> HTTP {status}")
            step += 1
            time.sleep(args.intervalo)
    except KeyboardInterrupt:
        print("\nSimulación detenida.")


if __name__ == "__main__":
    main()
