"""Pruebas de la API: vehículos, ingesta, seguimiento, seguridad y tiempo real."""
from datetime import datetime, timedelta, timezone

from tests.conftest import ADMIN_KEY, payload


# ------------------------------------------------------------- vehículos
def test_crear_vehiculo_requiere_clave_admin(client):
    body = {"id": "auto01", "name": "X"}
    assert client.post("/api/vehicles", json=body).status_code == 401
    assert client.post("/api/vehicles", json=body, headers={"X-Admin-Key": "mala"}).status_code == 401


def test_crear_vehiculo_deshabilitado_sin_admin_key(make_client):
    with make_client(admin_key="") as c:
        r = c.post("/api/vehicles", json={"id": "a", "name": "X"}, headers={"X-Admin-Key": ""})
        assert r.status_code == 403


def test_crear_vehiculo_devuelve_clave_y_no_duplica(client):
    h = {"X-Admin-Key": ADMIN_KEY}
    r = client.post("/api/vehicles", json={"id": "auto02", "name": "Dos"}, headers=h)
    assert r.status_code == 201
    assert len(r.json()["api_key"]) >= 32
    assert client.post("/api/vehicles", json={"id": "auto02", "name": "Dos"}, headers=h).status_code == 409
    # La clave no se vuelve a exponer
    assert "api_key" not in client.get("/api/vehicles/auto02").json()


def test_id_de_vehiculo_invalido(client):
    r = client.post("/api/vehicles", json={"id": "con espacios!", "name": "X"},
                    headers={"X-Admin-Key": ADMIN_KEY})
    assert r.status_code == 422


# ------------------------------------------------------------- ingesta
def test_ingesta_ok(client, vehicle):
    vid, key = vehicle
    r = client.post("/api/posicion", json=payload(), headers={"X-API-Key": key})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "stored": True, "reason": None}


def test_ingesta_rechaza_clave_mala_y_vehiculo_desconocido(client, vehicle):
    _, key = vehicle
    assert client.post("/api/posicion", json=payload(), headers={"X-API-Key": "mala"}).status_code == 401
    assert client.post("/api/posicion", json=payload("fantasma"), headers={"X-API-Key": key}).status_code == 401
    assert client.post("/api/posicion", json=payload()).status_code == 401


def test_clave_de_un_vehiculo_no_sirve_para_otro(client, vehicle):
    _, key1 = vehicle
    r = client.post("/api/vehicles", json={"id": "auto02", "name": "Dos"}, headers={"X-Admin-Key": ADMIN_KEY})
    assert client.post("/api/posicion", json=payload("auto02"), headers={"X-API-Key": key1}).status_code == 401
    assert client.post("/api/posicion", json=payload("auto02"),
                       headers={"X-API-Key": r.json()["api_key"]}).status_code == 200


def test_ingesta_valida_rangos(client, vehicle):
    _, key = vehicle
    assert client.post("/api/posicion", json=payload(lat=95), headers={"X-API-Key": key}).status_code == 422
    assert client.post("/api/posicion", json=payload(lon=-200), headers={"X-API-Key": key}).status_code == 422


def test_descarta_puntos_poco_fiables_pero_responde_200(client, vehicle):
    _, key = vehicle
    h = {"X-API-Key": key}
    r = client.post("/api/posicion", json=payload(lat=0, lon=0), headers=h)
    assert r.status_code == 200 and r.json()["stored"] is False
    r = client.post("/api/posicion", json=payload(hdop=50), headers=h)
    assert r.status_code == 200 and r.json()["stored"] is False
    assert client.get("/api/vehicles/auto01/track").json() == []


def test_velocidad_de_deriva_se_normaliza_a_cero(client, vehicle):
    _, key = vehicle
    client.post("/api/posicion", json=payload(kmh=0.68), headers={"X-API-Key": key})
    assert client.get("/api/fleet/latest").json()[0]["position"]["speed_kmh"] == 0


def test_hora_gps_futura_se_reemplaza_por_la_del_servidor(client, vehicle):
    _, key = vehicle
    futuro = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    client.post("/api/posicion", json=payload(ts=futuro), headers={"X-API-Key": key})
    rec = client.get("/api/fleet/latest").json()[0]["position"]["recorded_at"]
    assert datetime.fromisoformat(rec.replace("Z", "+00:00")) < datetime.now(timezone.utc) + timedelta(minutes=1)


def test_hora_gps_invalida_no_rompe(client, vehicle):
    _, key = vehicle
    r = client.post("/api/posicion", json=payload(ts="no-es-fecha"), headers={"X-API-Key": key})
    assert r.status_code == 200 and r.json()["stored"] is True


# ------------------------------------------------------------- seguimiento
def test_flota_estado_en_linea_y_sin_datos(client, vehicle):
    _, key = vehicle
    client.post("/api/vehicles", json={"id": "auto02", "name": "Sin datos"}, headers={"X-Admin-Key": ADMIN_KEY})
    client.post("/api/posicion", json=payload(), headers={"X-API-Key": key})
    fleet = {i["vehicle"]["id"]: i for i in client.get("/api/fleet/latest").json()}
    assert fleet["auto01"]["online"] is True
    assert fleet["auto01"]["position"]["lat"] == -18.0
    assert fleet["auto02"]["position"] is None and fleet["auto02"]["online"] is False


def test_vehiculo_sin_conexion_pasa_a_offline(make_client):
    with make_client(offline_after_s=0) as c:
        r = c.post("/api/vehicles", json={"id": "a", "name": "A"}, headers={"X-Admin-Key": ADMIN_KEY})
        c.post("/api/posicion", json=payload("a"), headers={"X-API-Key": r.json()["api_key"]})
        import time; time.sleep(1.1)
        assert c.get("/api/fleet/latest").json()[0]["online"] is False


def test_ultima_posicion_se_decide_por_hora_gps_no_por_llegada(client, vehicle):
    """Datos acumulados offline que llegan tarde no deben pisar la posición más nueva."""
    _, key = vehicle
    h = {"X-API-Key": key}
    ahora = datetime.now(timezone.utc)
    nuevo = (ahora - timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    viejo = (ahora - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    client.post("/api/posicion", json=payload(lat=-18.5, ts=nuevo), headers=h)
    client.post("/api/posicion", json=payload(lat=-18.1, ts=viejo), headers=h)  # llega después, pero es más vieja
    assert client.get("/api/fleet/latest").json()[0]["position"]["lat"] == -18.5


def test_recorrido_orden_limite_y_filtro_de_fechas(client, vehicle):
    _, key = vehicle
    base = datetime(2026, 10, 21, 12, 0, 0, tzinfo=timezone.utc)
    for i in range(10):
        ts = (base + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        client.post("/api/posicion", json=payload(lat=-18.0 - i * 0.001, ts=ts), headers={"X-API-Key": key})

    todos = client.get("/api/vehicles/auto01/track").json()
    assert len(todos) == 10
    assert [p["recorded_at"] for p in todos] == sorted(p["recorded_at"] for p in todos)  # cronológico

    ultimos = client.get("/api/vehicles/auto01/track?limit=3").json()
    assert [round(p["lat"], 3) for p in ultimos] == [-18.007, -18.008, -18.009]  # los 3 más recientes

    rango = client.get("/api/vehicles/auto01/track",
                       params={"since": "2026-10-21T12:03:00Z", "until": "2026-10-21T12:05:00Z"}).json()
    assert len(rango) == 3


def test_recorrido_de_vehiculo_inexistente_da_404(client):
    assert client.get("/api/vehicles/nadie/track").status_code == 404


# ------------------------------------------------------------- seguridad del observador
def test_observador_protegido_con_clave(make_client):
    with make_client(viewer_user="admin", viewer_password="clave123") as c:
        for url in ("/", "/api/fleet/latest", "/api/vehicles"):
            assert c.get(url).status_code == 401
        assert c.get("/", auth=("admin", "mala")).status_code == 401
        assert c.get("/", auth=("admin", "clave123")).status_code == 200
        assert c.get("/api/fleet/latest", auth=("admin", "clave123")).status_code == 200
        assert c.get("/health").status_code == 200  # público a propósito


def test_mapa_abierto_si_no_hay_clave_de_observador(client):
    assert client.get("/").status_code == 200
    assert "GPS Tracker" in client.get("/").text


def test_archivos_estaticos_se_sirven(client):
    assert client.get("/static/js/map.js").status_code == 200
    assert client.get("/static/vendor/leaflet/leaflet.js").status_code == 200


# ------------------------------------------------------------- tiempo real
def test_websocket_recibe_actualizacion_al_llegar_una_posicion(client, vehicle):
    _, key = vehicle
    with client.websocket_connect("/ws/fleet") as ws:
        client.post("/api/posicion", json=payload(lat=-18.123456), headers={"X-API-Key": key})
        msg = ws.receive_json()
    assert msg["type"] == "update"
    assert msg["item"]["vehicle"]["id"] == "auto01"
    assert msg["item"]["position"]["lat"] == -18.123456
    assert msg["item"]["online"] is True


def test_websocket_no_recibe_puntos_descartados(client, vehicle):
    _, key = vehicle
    with client.websocket_connect("/ws/fleet") as ws:
        client.post("/api/posicion", json=payload(lat=0, lon=0), headers={"X-API-Key": key})
        client.post("/api/posicion", json=payload(lat=-18.5), headers={"X-API-Key": key})
        assert ws.receive_json()["item"]["position"]["lat"] == -18.5  # el 0,0 nunca se difundió


def test_websocket_exige_clave_si_esta_configurada(make_client):
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with make_client(viewer_password="clave123") as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws/fleet"):
                pass
        import base64
        token = base64.b64encode(b"admin:clave123").decode()
        with c.websocket_connect("/ws/fleet", headers={"Authorization": f"Basic {token}"}):
            pass  # conecta bien
