"""Servicio de análisis de fincas: cruce exacto con Catastro y capa opcional Red Natura 2000."""

from __future__ import annotations

from dataclasses import dataclass, field

from pyproj import CRS
from shapely.geometry import MultiPolygon, Polygon
from shapely.validation import make_valid

from app.config import get_settings
from app.services.catastro import CatastroClient, EstadoCapa
from app.services.geo import (
    ETRS89_GEOGRAPHIC_CRS,
    ValidatedGeometry,
    extract_polygonal_geometry,
    reproject_geometry,
    validate_and_prepare_finca,
)
from app.services.red_natura import RedNaturaClient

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
class RedNaturaAnalisis:
    """Resultado del cruce exacto entre una finca y un espacio de la Red Natura 2000."""

    codigo: str
    nombre: str
    figura: str
    area_dentro_m2: float
    ha_dentro: float
    pct_finca: float
    geometry_recortada_4258: Polygon | MultiPolygon


@dataclass(frozen=True)
class CapaResultado:
    """Estado de una capa externa consultada durante el análisis."""

    capa: str
    estado: EstadoCapa
    motivo: str | None = None


@dataclass(frozen=True)
class FincaAnalisis:
    """Resultado completo del análisis geográfico, catastral y ambiental de una finca."""

    utm_epsg: int
    superficie_m2: float
    superficie_ha: float
    geometry_4258: Polygon | MultiPolygon
    parcelas: list[ParcelaAnalisis]
    capas: list[CapaResultado]
    red_natura_2000: list[RedNaturaAnalisis] = field(default_factory=list)


def _cruzar_catastro(
    validated: ValidatedGeometry,
    client: CatastroClient,
) -> tuple[list[ParcelaAnalisis], CapaResultado]:
    """Consulta el Catastro por BBOX y recorta las parcelas en el huso UTM de la finca."""
    min_lon, min_lat, max_lon, max_lat = validated.geometry_4258.bounds
    catastro_res = client.fetch_parcels_by_bbox(min_lon, min_lat, max_lon, max_lat)

    if catastro_res.estado != "ok":
        return [], CapaResultado(
            capa="catastro",
            estado=catastro_res.estado,
            motivo=catastro_res.motivo,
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

        clipped_utm = extract_polygonal_geometry(finca_utm.intersection(parcel_utm))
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

    return parcelas_resultado, capa


def _cruzar_red_natura(
    validated: ValidatedGeometry,
    client: RedNaturaClient,
) -> tuple[list[RedNaturaAnalisis], CapaResultado]:
    """Consulta el WFS oficial de Red Natura 2000 (MITECO) y recorta la intersección exacta."""
    min_lon, min_lat, max_lon, max_lat = validated.geometry_4258.bounds
    rn_res = client.fetch_sites_by_bbox(min_lon, min_lat, max_lon, max_lat)

    if rn_res.estado != "ok":
        return [], CapaResultado(
            capa="red_natura_2000",
            estado=rn_res.estado,
            motivo=rn_res.motivo,
        )

    utm_crs = CRS.from_epsg(validated.utm_epsg)
    finca_utm = validated.geometry_utm

    espacios_resultado: list[RedNaturaAnalisis] = []
    seen_codes: set[str] = set()

    for site in rn_res.espacios:
        dedup_key = f"{site.codigo}:{site.figura}"
        if dedup_key in seen_codes:
            continue
        seen_codes.add(dedup_key)

        site_utm = reproject_geometry(site.geometry_4258, ETRS89_GEOGRAPHIC_CRS, utm_crs)
        if not site_utm.is_valid:
            repaired = extract_polygonal_geometry(make_valid(site_utm))
            if repaired is None:
                continue
            site_utm = repaired

        clipped_utm = extract_polygonal_geometry(finca_utm.intersection(site_utm))
        if clipped_utm is None:
            continue

        area_dentro_m2 = float(clipped_utm.area)
        if area_dentro_m2 < MIN_INTERSECTION_AREA_M2:
            continue

        clipped_4258 = extract_polygonal_geometry(
            reproject_geometry(clipped_utm, utm_crs, ETRS89_GEOGRAPHIC_CRS)
        )
        if clipped_4258 is None:
            continue

        ha_dentro = area_dentro_m2 / 10_000.0
        pct_finca = min(100.0, (area_dentro_m2 / validated.area_m2) * 100.0)

        espacios_resultado.append(
            RedNaturaAnalisis(
                codigo=site.codigo,
                nombre=site.nombre,
                figura=site.figura,
                area_dentro_m2=area_dentro_m2,
                ha_dentro=round(ha_dentro, 4),
                pct_finca=round(pct_finca, 2),
                geometry_recortada_4258=clipped_4258,
            )
        )

    espacios_resultado.sort(key=lambda item: item.area_dentro_m2, reverse=True)

    if not espacios_resultado:
        capa = CapaResultado(
            capa="red_natura_2000",
            estado="vacio",
            motivo="La finca no intersecta con ningún espacio protegido de la Red Natura 2000.",
        )
    else:
        capa = CapaResultado(capa="red_natura_2000", estado="ok", motivo=None)

    return espacios_resultado, capa


def analizar_finca_validada(
    validated: ValidatedGeometry,
    *,
    catastro_client: CatastroClient | None = None,
    red_natura_client: RedNaturaClient | None = None,
    include_red_natura: bool | None = None,
) -> FincaAnalisis:
    """Ejecuta el cruce catastral y ambiental sobre una geometría ya validada."""
    c_client = catastro_client or CatastroClient()
    parcelas, capa_catastro = _cruzar_catastro(validated, c_client)
    capas: list[CapaResultado] = [capa_catastro]

    use_rn = get_settings().red_natura_enabled if include_red_natura is None else include_red_natura
    espacios_rn: list[RedNaturaAnalisis] = []
    if use_rn:
        rn_client = red_natura_client or RedNaturaClient()
        espacios_rn, capa_rn = _cruzar_red_natura(validated, rn_client)
        capas.append(capa_rn)

    return FincaAnalisis(
        utm_epsg=validated.utm_epsg,
        superficie_m2=validated.area_m2,
        superficie_ha=round(validated.area_ha, 4),
        geometry_4258=validated.geometry_4258,
        parcelas=parcelas,
        capas=capas,
        red_natura_2000=espacios_rn,
    )


def analizar_finca(
    wkt_str: str | None,
    crs_str: str | None,
    catastro_client: CatastroClient | None = None,
    red_natura_client: RedNaturaClient | None = None,
    include_red_natura: bool | None = None,
) -> FincaAnalisis:
    """Valida la finca, consulta el Catastro (y opcionalmente Red Natura 2000) y recorta geometrías."""
    validated = validate_and_prepare_finca(wkt_str, crs_str)
    return analizar_finca_validada(
        validated,
        catastro_client=catastro_client,
        red_natura_client=red_natura_client,
        include_red_natura=include_red_natura,
    )
