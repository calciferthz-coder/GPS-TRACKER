"""
CONTROLADOR: canal en tiempo real (WebSocket).

El navegador se conecta a /ws/fleet y recibe un mensaje JSON cada vez que
cualquier vehículo reporta una posición nueva:

    {"type": "update", "item": { ...FleetItem... }}

El navegador envía "ping" cada ~25 s para que ngrok/proxies no cierren la conexión inactiva.
"""
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.security import viewer_authorized

router = APIRouter(tags=["Tiempo real"])


@router.websocket("/ws/fleet")
async def fleet_socket(ws: WebSocket):
    container = ws.app.state.container
    if not viewer_authorized(ws.headers.get("authorization"), container.settings):
        await ws.close(code=4401)  # rechazado antes de aceptar
        return
    await container.hub.connect(ws)
    try:
        while True:
            await ws.receive_text()  # solo mantenemos viva la conexión; ignoramos el contenido
    except WebSocketDisconnect:
        pass
    finally:
        container.hub.disconnect(ws)
