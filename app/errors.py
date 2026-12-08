"""
Errores de negocio (dominio).

Los SERVICIOS lanzan estas excepciones sin saber nada de HTTP.
Los CONTROLADORES las traducen a códigos HTTP.
"""


class DomainError(Exception):
    """Base de todos los errores de negocio."""


class InvalidDeviceCredentials(DomainError):
    """El vehículo no existe o su clave es incorrecta."""


class VehicleDisabled(DomainError):
    """El vehículo existe pero fue desactivado."""


class VehicleAlreadyExists(DomainError):
    """Ya hay un vehículo con ese id."""


class VehicleNotFound(DomainError):
    """No existe un vehículo con ese id."""


class GeofenceNotFound(DomainError):
    """No existe una geocerca con ese identificador."""


class GeofenceAlreadyExists(DomainError):
    """Ya existe una geocerca con ese nombre."""


class InvalidGeofenceData(DomainError):
    """Los datos proporcionados para la geocerca son inválidos."""

class GeofenceGroupNotFound(DomainError):
    """No existe un grupo de geocercas con ese identificador."""


class GeofenceGroupAlreadyExists(DomainError):
    """Ya existe un grupo de geocercas con ese nombre."""
