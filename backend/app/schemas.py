"""Esquemas Pydantic de entrada y salida para el contrato REST de la API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class FincaCreateRequest(BaseModel):
    """Cuerpo esperado en POST /fincas."""

    nombre: str | None = Field(default=None, description="Nombre descriptivo de la finca.")
    geometria: str | None = Field(default=None, description="Polígono en formato WKT.")
    crs: str | None = Field(
        default=None,
        description="Sistema de coordenadas de entrada (ej. EPSG:23030, EPSG:4326).",
    )


class ParcelaOut(BaseModel):
    """Parcela catastral recortada incluida en el detalle de una finca."""

    model_config = ConfigDict(from_attributes=True)

    refcat: str
    ha_dentro: float
    pct_finca: float
    pct_parcela: float
    geometria_geojson: dict[str, Any]


class EspacioRedNaturaOut(BaseModel):
    """Espacio protegido Red Natura 2000 recortado contra la finca."""

    model_config = ConfigDict(from_attributes=True)

    codigo: str
    nombre: str
    figura: str
    ha_dentro: float
    pct_finca: float
    geometria_geojson: dict[str, Any]


class CapaOut(BaseModel):
    """Estado de una capa externa consultada para una finca."""

    model_config = ConfigDict(from_attributes=True)

    capa: str
    estado: Literal["ok", "vacio", "fallida", "pendiente"]
    motivo: str | None = None


class FincaListItem(BaseModel):
    """Elemento devuelto por GET /fincas."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    superficie_ha: float


class FincaDetailOut(BaseModel):
    """Respuesta completa de una finca en POST /fincas y GET /fincas/{id}."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    superficie_ha: float
    parcelas: list[ParcelaOut]
    red_natura_2000: list[EspacioRedNaturaOut]
    capas: list[CapaOut]
    crs_origen: str
    geometria_geojson: dict[str, Any]
    creada_en: datetime
