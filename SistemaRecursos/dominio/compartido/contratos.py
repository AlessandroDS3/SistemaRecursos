from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol, TypedDict


class FilaHistorialEstado(TypedDict):
    id_historial_estado: int
    entidad: str
    id_entidad: int | None
    fecha: datetime
    estado_anterior: str | None
    estado_nuevo: str
    registrado_por: str | None
    observacion: str | None
    dni_responsable: str | None
    dni_objetivo: str | None
    datos: str | None


class IRepositorioTransaccional(Protocol):
    """Una operación independiente que conserva bloqueos hasta confirmar o revertir."""

    def transaccion(self) -> AbstractContextManager: ...
    def consultar_cuenta_con_rol(self, identificador: int) -> dict | None: ...
    def consultar_fecha_actual(self) -> datetime: ...
    def registrar_historial_estado(
        self,
        entidad: str,
        identificador: int | None,
        anterior: str | None,
        nuevo: str,
        dni_responsable: str | None,
        observacion: str,
        *,
        dni_objetivo: str | None = None,
        datos: dict[str, object] | None = None,
    ) -> int: ...
    def consultar_historial_estado(self, entidad: str, identificador: int) -> list[FilaHistorialEstado]: ...
