"""
Seguridad HTTP: quién puede hacer qué. Hay TRES tipos de actores, cada uno con su credencial:

  | Actor           | Qué hace                         | Credencial                      |
  |-----------------|----------------------------------|---------------------------------|
  | Dispositivo GPS | enviar posiciones                | cabecera X-API-Key (una por GPS)|
  | Administrador   | crear vehículos (API)            | cabecera X-Admin-Key            |
  | Observador      | ver el mapa y consultar la flota | usuario/clave HTTP Basic        |

Se usan como `dependencies=[Depends(...)]` en los controladores.
"""
from __future__ import annotations

import base64
import hmac

from fastapi import Header, HTTPException, Request

from app.config import Settings
from app.container import Container


def get_container(request: Request) -> Container:
    return request.app.state.container


def viewer_authorized(auth_header: str | None, settings: Settings) -> bool:
    """¿La cabecera `Authorization: Basic ...` es válida? (también se usa en WebSocket)"""
    if not settings.viewer_password:
        return True  # sin clave configurada = acceso abierto (solo para red local)
    if not auth_header or not auth_header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
    except Exception:
        return False
    user, _, password = decoded.partition(":")
    return (hmac.compare_digest(user.encode(), settings.viewer_user.encode())
            and hmac.compare_digest(password.encode(), settings.viewer_password.encode()))


def require_viewer(request: Request) -> None:
    settings = get_container(request).settings
    if not viewer_authorized(request.headers.get("authorization"), settings):
        raise HTTPException(
            status_code=401,
            detail="Autenticación requerida",
            headers={"WWW-Authenticate": 'Basic realm="GPS Tracker"'},
        )


def require_admin(request: Request, x_admin_key: str = Header(default="")) -> None:
    expected = get_container(request).settings.admin_key
    if not expected:
        raise HTTPException(403, "API de administración deshabilitada: define ADMIN_KEY en .env")
    if not hmac.compare_digest(x_admin_key.encode(), expected.encode()):
        raise HTTPException(401, "Clave de administrador inválida")
