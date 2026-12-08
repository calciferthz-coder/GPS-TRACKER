"""Ayudas compartidas por las herramientas de línea de comandos."""
from app.config import BASE_DIR, Settings, load_settings


def load_env() -> Settings:
    """Carga el archivo .env (si existe) y devuelve la misma configuración que usa el servidor."""
    try:
        from dotenv import load_dotenv
        load_dotenv(BASE_DIR / ".env")
    except ImportError:
        pass  # sin python-dotenv se usan solo las variables del sistema
    return load_settings()
