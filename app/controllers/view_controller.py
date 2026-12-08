"""
CONTROLADOR de VISTAS: entrega las páginas HTML.

La VISTA es lo que está en `app/views/` (plantillas + CSS + JavaScript).
Este controlador solo prepara los datos de configuración y renderiza la plantilla.
"""
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates


from app.security import get_container, require_viewer

VIEWS_DIR = Path(__file__).resolve().parent.parent / "views"
templates = Jinja2Templates(directory=str(VIEWS_DIR / "templates"))

router = APIRouter(include_in_schema=False)


@router.get("/", dependencies=[Depends(require_viewer)])
def map_page(request: Request):
    s = get_container(request).settings
    client_config = {
        "center": [s.map_center_lat, s.map_center_lon],
        "zoom": s.map_zoom,
        "offlineAfterS": s.offline_after_s,
        "trailPoints": s.trail_points,
    }
    return templates.TemplateResponse(request, "map.html", {"client_config": client_config})

@router.get("/configuracion", dependencies=[Depends(require_viewer)])
def settings_page(request: Request):
    return templates.TemplateResponse(request, "settings.html", {})


@router.get("/health")
def health():
    """Para comprobar que el servidor vive (sin autenticación, no expone datos)."""
    return {"status": "ok"}

@router.get("/historial", dependencies=[Depends(require_viewer)])
def history_page(request: Request):
    return templates.TemplateResponse(request, "history.html", {})


@router.get("/alertas", dependencies=[Depends(require_viewer)])
def alerts_page(request: Request):
    return templates.TemplateResponse(request, "alerts.html", {})

@router.get("/geocercas", dependencies=[Depends(require_viewer)])
def geofences_page(request: Request):
    s = get_container(request).settings

    client_config = {
        "center": [s.map_center_lat, s.map_center_lon],
        "zoom": s.map_zoom,
    }

    return templates.TemplateResponse(
        request,
        "geofences.html",
        {"client_config": client_config}
    )