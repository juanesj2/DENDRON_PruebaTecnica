"""Servicio de análisis catastral de fincas: recorte exacto y cálculo de porcentajes."""

from __future__ import annotations

from dataclasses import dataclass

from pyproj import CRS
from shapely.geometry import MultiPolygon, Polygon
from shapely.validation import make_valid

from app.services.catastro import CatastroClient, EstadoCapa
from app.services.geo import (
    ETRS89_GEOGRAPHIC_CRS,
    extract_polygonal_geometry,
    reproject_geometry,
    validate_and_prepare_finca,
)

# Umbral mínimo de intersección (0.01 m² = 100 cm²) para ignorar roces numéricos de frontera
MIN_INTERSECTION_AREA_M2 = 0.01


@dataclass(frozen=True)
class ParcelaAnalisis:
    """Resultado del cruce exacto entre una finca y una parcela catastral."""

    refcat: str
    area_dentro_m2: float
    area_parcela_m2: float
    area_catastro_m2: float | None
    ha_dentro: float
    pct_finca: float
    pct_parcela: float
    geometry_recortada_4258: Polygon | MultiPolygon


@dataclass(frozen=True)
class CapaResultado:
    """Estado de una capa externa consultada durante el análisis."""

    capa: str
    estado: EstadoCapa
    motivo: str | None = None


@dataclass(frozen=True)
class FincaAnalisis:
    """Resultado completo del análisis geográfico y catastral de una finca."""

    utm_epsg: int
    superficie_m2: float
    superficie_ha: float
    geometry_4258: Polygon | MultiPolygon
    parcelas: list[ParcelaAnalisis]
    capas: list[CapaResultado]


def analizar_finca(
    wkt_str: str | None,
    crs_str: str | None,
    catastro_client: CatastroClient | None = None,
) -> FincaAnalisis:
    """Valida la finca, consulta el Catastro y calcula las parcelas recortadas.

    - Valida CRS y topología sin autorreparar la geometría de entrada (GeoValidationError).
    - Consulta el WFS del Catastro en EPSG:4258.
    - Realiza el recorte exacto y cálculo de superficies en el huso ETRS89/UTM
      correspondiente a la finca (garantizando aditividad exacta en metros y coherencia
      con el sistema métrico oficial del Catastro).
    - Devuelve la geometría de la finca y de cada parcela recortada en EPSG:4258 para el mapa.
    """
    validated = validate_and_prepare_finca(wkt_str, crs_str)
    client = catastro_client or CatastroClient()

    min_lon, min_lat, max_lon, max_lat = validated.geometry_4258.bounds
    catastro_res = client.fetch_parcels_by_bbox(min_lon, min_lat, max_lon, max_lat)

    if catastro_res.estado != "ok":
        return FincaAnalisis(
            utm_epsg=validated.utm_epsg,
            superficie_m2=validated.area_m2,
            superficie_ha=round(validated.area_ha, 4),
            geometry_4258=validated.geometry_4258,
            parcelas=[],
            capas=[
                CapaResultado(
                    capa="catastro",
                    estado=catastro_res.estado,
                    motivo=catastro_res.motivo,
                )
            ],
        )

    utm_crs = CRS.from_epsg(validated.utm_epsg)
    finca_utm = validated.geometry_utm

    parcelas_resultado: list[ParcelaAnalisis] = []
    seen_refcats: set[str] = set()

    for parcel in catastro_res.parcelas:
        if parcel.refcat in seen_refcats:
            continue
        seen_refcats.add(parcel.refcat)

        parcel_utm = reproject_geometry(parcel.geometry_4258, ETRS89_GEOGRAPHIC_CRS, utm_crs)
        if not parcel_utm.is_valid:
            # Solo sanitizamos geometrías externas del Catastro si llegaran con algún
            # artefacto topológico de origen; nunca se repara la geometría de entrada del usuario.
            repaired = extract_polygonal_geometry(make_valid(parcel_utm))
            if repaired is None:
                continue
            parcel_utm = repaired

        raw_intersection = finca_utm.intersection(parcel_utm)
        clipped_utm = extract_polygonal_geometry(raw_intersection)
        if clipped_utm is None:
            continue

        area_dentro_m2 = float(clipped_utm.area)
        if area_dentro_m2 < MIN_INTERSECTION_AREA_M2:
            continue

        area_parcela_m2 = float(parcel_utm.area)
        if area_parcela_m2 <= 0:
            continue

        clipped_4258 = extract_polygonal_geometry(
            reproject_geometry(clipped_utm, utm_crs, ETRS89_GEOGRAPHIC_CRS)
        )
        if clipped_4258 is None:
            continue

        ha_dentro = area_dentro_m2 / 10_000.0
        pct_finca = (area_dentro_m2 / validated.area_m2) * 100.0
        pct_parcela = min(100.0, (area_dentro_m2 / area_parcela_m2) * 100.0)

        parcelas_resultado.append(
            ParcelaAnalisis(
                refcat=parcel.refcat,
                area_dentro_m2=area_dentro_m2,
                area_parcela_m2=area_parcela_m2,
                area_catastro_m2=parcel.area_catastro_m2,
                ha_dentro=round(ha_dentro, 4),
                pct_finca=round(pct_finca, 2),
                pct_parcela=round(pct_parcela, 2),
                geometry_recortada_4258=clipped_4258,
            )
        )

    parcelas_resultado.sort(key=lambda item: item.area_dentro_m2, reverse=True)

    if not parcelas_resultado:
        capa = CapaResultado(
            capa="catastro",
            estado="vacio",
            motivo=(
                "Las parcelas devueltas por el Catastro en el rectángulo envolvente "
                "no intersecan con el polígono exacto de la finca."
            ),
        )
    else:
        capa = CapaResultado(capa="catastro", estado="ok", motivo=None)

    return FincaAnalisis(
        utm_epsg=validated.utm_epsg,
        superficie_m2=validated.area_m2,
        superficie_ha=round(validated.area_ha, 4),
        geometry_4258=validated.geometry_4258,
        parcelas=parcelas_resultado,
        capas=[capa],
    )
