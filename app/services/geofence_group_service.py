"""SERVICIO de grupos de geocercas: reglas de negocio (nombres únicos, colores válidos)."""
from __future__ import annotations

import re

from app.errors import GeofenceGroupAlreadyExists, GeofenceGroupNotFound, InvalidGeofenceData
from app.models.geofence_group import GeofenceGroup
from app.repositories.geofence_group_repository import GeofenceGroupRepository
from app.timeutil import utcnow

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class GeofenceGroupService:
    def __init__(self, groups: GeofenceGroupRepository):
        self.groups = groups

    @staticmethod
    def _clean(name: str, color: str) -> tuple[str, str]:
        name = name.strip() if isinstance(name, str) else ""
        if not name:
            raise InvalidGeofenceData("El nombre del grupo no puede estar vacío")
        if len(name) > 60:
            raise InvalidGeofenceData("El nombre del grupo admite hasta 60 caracteres")
        color = (color or "#16a34a").strip()
        if not HEX_COLOR_RE.match(color):
            raise InvalidGeofenceData("El color debe ser hexadecimal (#RRGGBB)")
        return name, color

    def list(self) -> list[GeofenceGroup]:
        return self.groups.list()

    def get(self, group_id: int) -> GeofenceGroup:
        group = self.groups.get(group_id)
        if group is None:
            raise GeofenceGroupNotFound(f"No existe el grupo con ID {group_id}")
        return group

    def create(self, name: str, color: str = "#16a34a") -> GeofenceGroup:
        name, color = self._clean(name, color)
        if self.groups.get_by_name(name):
            raise GeofenceGroupAlreadyExists(f"Ya existe un grupo llamado «{name}»")
        return self.groups.add(name, color, utcnow())

    def update(self, group_id: int, name: str, color: str = "#16a34a") -> GeofenceGroup:
        name, color = self._clean(name, color)
        same_name = self.groups.get_by_name(name)
        if same_name and same_name.id != group_id:
            raise GeofenceGroupAlreadyExists(f"Ya existe un grupo llamado «{name}»")
        if not self.groups.update(group_id, name, color):
            raise GeofenceGroupNotFound(f"No existe el grupo con ID {group_id}")
        return self.get(group_id)

    def delete(self, group_id: int) -> None:
        if not self.groups.delete(group_id):
            raise GeofenceGroupNotFound(f"No existe el grupo con ID {group_id}")
