"""
Tiempo real: difusión de posiciones a los navegadores conectados por WebSocket.

Flujo:  firmware -> POST /api/posicion -> se guarda -> `hub.broadcast()` -> todos los mapas abiertos.

LIMITACIÓN CONOCIDA: el hub vive en la memoria de UN proceso. Si algún día corres
varios procesos/servidores, reemplaza esta clase por Redis Pub/Sub (misma interfaz:
`connect`, `disconnect`, `broadcast`). El resto del código no cambia.
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import WebSocket

from app.models.alert import Alert
from app.models.position import FleetItem

log = logging.getLogger("tracker.realtime")


class FleetHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, item: FleetItem) -> None:
        """Envía la actualización a todos. Un cliente lento o caído no bloquea a los demás por más de 2 s."""
        await self._send_all({"type": "update", "item": item.model_dump(mode="json")})

    async def broadcast_alert(self, alert: Alert) -> None:
        """Avisa a todos los navegadores abiertos de una alerta nueva."""
        await self._send_all({"type": "alert", "alert": alert.model_dump(mode="json")})

    async def _send_all(self, message: dict) -> None:
        async def send(ws: WebSocket) -> None:
            try:
                await asyncio.wait_for(ws.send_json(message), timeout=2)
            except Exception:  # cliente desconectado o demasiado lento
                self.disconnect(ws)

        if self._clients:
            await asyncio.gather(*(send(ws) for ws in list(self._clients)))
