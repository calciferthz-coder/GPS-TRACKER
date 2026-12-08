"""
Fixtures de pruebas. Cada prueba usa una base de datos temporal nueva.

IMPORTANTE: DB_PATH se fija ANTES de importar `app.main`, porque ese módulo crea
`app` al importarse y así no toca tu base de datos real.
"""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="gps_import_"), "import.db"))

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ADMIN_KEY = "admin-secret"


@pytest.fixture
def make_client(tmp_path):
    """Fábrica: crea un cliente con ajustes personalizados. Úsala con `with`."""
    def _make(**overrides):
        params = {"db_path": str(tmp_path / "test.db"), "admin_key": ADMIN_KEY, **overrides}
        return TestClient(create_app(Settings(**params)))
    return _make


@pytest.fixture
def client(make_client):
    with make_client() as c:
        yield c


@pytest.fixture
def vehicle(client):
    """Registra 'auto01' y devuelve (id, api_key)."""
    r = client.post("/api/vehicles", headers={"X-Admin-Key": ADMIN_KEY},
                    json={"id": "auto01", "name": "Auto de prueba", "plate": "ABC-123"})
    assert r.status_code == 201, r.text
    return "auto01", r.json()["api_key"]


def payload(vehicle_id="auto01", **kw):
    base = {"id": vehicle_id, "lat": -18.0, "lon": -70.24, "kmh": 30.0, "sats": 9, "hdop": 1.0}
    base.update(kw)
    return base
