"""
Claves de dispositivo: se generan seguras y se guardan SOLO como hash (SHA-256).
Si alguien roba la base de datos, no obtiene las claves de tus GPS.

SHA-256 simple es suficiente aquí porque las claves son aleatorias y largas
(no son contraseñas humanas, que sí requerirían bcrypt/argon2).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets


def generate_key() -> str:
    """Clave aleatoria de ~43 caracteres."""
    return secrets.token_urlsafe(32)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def verify_key(key: str, stored_hash: str) -> bool:
    """Comparación en tiempo constante (evita ataques por medición de tiempos)."""
    return hmac.compare_digest(hash_key(key), stored_hash)
