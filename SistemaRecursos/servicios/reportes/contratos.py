"""Operaciones de consulta requeridas por los reportes."""

from typing import Protocol

from servicios.reportes.filtro_reporte import FiltroReporte


class IRepositorioReporte(Protocol):
    def consultar_filas_reporte(self, filtro: FiltroReporte) -> list[dict]: ...
    def consultar_historial(self, filtro: FiltroReporte, historial_propio: bool = False) -> dict: ...
