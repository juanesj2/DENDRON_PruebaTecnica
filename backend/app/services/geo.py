"""Motor geoespacial: validación de entrada, reproyección a ETRS89/UTM y cálculo de superficies."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import shapely
from pyproj import CRS, Geod, Transformer
from pyproj.exceptions import CRSError
from shapely import wkt as shapely_wkt
from shapely.errors import GEOSException
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, mapping
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient
from shapely.validation import explain_validity

ETRS89_GEOGRAPHIC_CRS = CRS.from_epsg(4258)
GRS80_GEOD = Geod(ellps="GRS80")


class GeoValidationError(ValueError):
    """Error de validación de geometría o sistema de coordenadas (CRS)."""


@dataclass(frozen=True)
class ValidatedGeometry:
    """Resultado de validar y reproyectar una geometría de entrada."""

    source_crs: CRS
    source_crs_str: str
    utm_epsg: int
    geometry_source: Polygon | MultiPolygon
    geometry_4258: Polygon | MultiPolygon
    geometry_utm: Polygon | MultiPolygon
    area_m2: float
    area_ha: float


def reproject_geometry(geom: BaseGeometry, source_crs: CRS, target_crs: CRS) -> BaseGeometry:
    """Reproyecta cualquier geometría Shapely usando transformación vectorizada sin warnings."""
    if source_crs == target_crs or geom.is_empty:
        return geom

    transformer = Transformer.from_crs(source_crs, target_crs, always_xy=True)

    def _transform_coords(coords: np.ndarray) -> np.ndarray:
        if coords.size == 0:
            return coords
        xs, ys = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack((xs, ys))

    return shapely.transform(geom, _transform_coords)


def parse_crs(crs_str: str | None) -> CRS:
    """Valida y parsea un código CRS. Rechaza entradas vacías o nulas sin suponer ninguno."""
    if crs_str is None or not isinstance(crs_str, str) or not crs_str.strip():
        raise GeoValidationError(
            "No se ha indicado el sistema de coordenadas (CRS). "
            "No se puede suponer uno automáticamente porque un datum incorrecto "
            "puede desplazar la finca cientos de metros."
        )

    cleaned = crs_str.strip()
    try:
        return CRS.from_user_input(cleaned)
    except CRSError as exc:
        raise GeoValidationError(
            f"El sistema de coordenadas «{cleaned}» no es válido o no se reconoce "
            f"(ejemplos válidos: EPSG:23030, EPSG:25830, EPSG:4258, EPSG:4326)."
        ) from exc


def _translate_validity_reason(reason: str) -> str:
    """Traduce los motivos habituales de invalidez topológica de GEOS a español claro."""
    lower = reason.lower()
    if "ring self-intersection" in lower:
        return f"el contorno del polígono se cruza consigo mismo ({reason})"
    if "self-intersection" in lower:
        return f"el límite de la finca se cruza consigo mismo ({reason})"
    if "too few points" in lower:
        return f"el polígono no tiene suficientes vértices para cerrarse ({reason})"
    if "hole lies outside shell" in lower:
        return f"un hueco interior queda fuera del contorno principal ({reason})"
    if "nested shells" in lower:
        return f"hay contornos superpuestos o anidados de forma incorrecta ({reason})"
    return reason


def _assert_finite_coords(geom: BaseGeometry) -> None:
    """Comprueba que todas las coordenadas de la geometría son finitas."""
    minx, miny, maxx, maxy = geom.bounds
    if not all(math.isfinite(v) for v in (minx, miny, maxx, maxy)):
        raise GeoValidationError("La geometría contiene coordenadas no numéricas o infinitas.")


def parse_and_validate_wkt(wkt_str: str | None) -> Polygon | MultiPolygon:
    """Parsea un WKT y comprueba que sea un polígono válido sin repararlo automáticamente."""
    if wkt_str is None or not isinstance(wkt_str, str) or not wkt_str.strip():
        raise GeoValidationError("No se ha proporcionado ninguna geometría en formato WKT.")

    try:
        geom = shapely_wkt.loads(wkt_str.strip())
    except (GEOSException, TypeError, ValueError) as exc:
        raise GeoValidationError(
            "La geometría WKT no tiene un formato válido. "
            "Revisa los paréntesis, las comas y que el polígono esté cerrado."
        ) from exc

    if geom.is_empty:
        raise GeoValidationError("La geometría está vacía.")

    if not isinstance(geom, (Polygon, MultiPolygon)):
        raise GeoValidationError(
            f"La geometría debe ser un polígono (POLYGON o MULTIPOLYGON), "
            f"pero se recibió {geom.geom_type}."
        )

    _assert_finite_coords(geom)

    if not geom.is_valid:
        raw_reason = explain_validity(geom)
        readable_reason = _translate_validity_reason(raw_reason)
        raise GeoValidationError(
            f"La geometría no es válida: {readable_reason}. "
            "Se rechaza sin repararla automáticamente porque cualquier reparación "
            "modificaría la superficie real de la finca."
        )

    return geom


def reproject_to_etrs89(
    geom: Polygon | MultiPolygon,
    source_crs: CRS,
) -> Polygon | MultiPolygon:
    """Reproyecta una geometría desde su CRS de origen a ETRS89 geográfico (EPSG:4258, lon/lat)."""
    if source_crs.is_geographic:
        minx, miny, maxx, maxy = geom.bounds
        if not (
            -180.0 <= minx <= 180.0
            and -180.0 <= maxx <= 180.0
            and -90.0 <= miny <= 90.0
            and -90.0 <= maxy <= 90.0
        ):
            raise GeoValidationError(
                "Las coordenadas están fuera del rango geográfico válido "
                "(-180° a 180° en longitud, -90° a 90° en latitud). "
                "Comprueba si el sistema de coordenadas indicado corresponde realmente a los datos."
            )

    reprojected = reproject_geometry(geom, source_crs, ETRS89_GEOGRAPHIC_CRS)

    if reprojected.is_empty:
        raise GeoValidationError("La geometría quedó vacía tras reproyectarla a EPSG:4258.")

    _assert_finite_coords(reprojected)

    minx, miny, maxx, maxy = reprojected.bounds
    if not (
        -180.0 <= minx <= 180.0
        and -180.0 <= maxx <= 180.0
        and -90.0 <= miny <= 90.0
        and -90.0 <= maxy <= 90.0
    ):
        raise GeoValidationError(
            "Al transformar la geometría a ETRS89 (EPSG:4258) las coordenadas resultantes "
            "quedan fuera de rango geográfico. Verifica que el CRS coincide con las coordenadas."
        )

    if not isinstance(reprojected, (Polygon, MultiPolygon)):
        raise GeoValidationError("Error al reproyectar la geometría poligonal a EPSG:4258.")

    return reprojected


def get_etrs89_utm_epsg(geom_4258: BaseGeometry) -> int:
    """Determina el código EPSG UTM adecuado según el centroide en EPSG:4258.

    En España y Europa (husos 28 a 38 del hemisferio norte) devuelve el sistema
    oficial ETRS89 / UTM (EPSG:25828 a EPSG:25838); fuera de ese rango usa WGS84 / UTM.
    """
    centroid = geom_4258.centroid
    zone = math.floor((centroid.x + 180.0) / 6.0) + 1
    zone = max(1, min(60, zone))
    if centroid.y >= 0 and 28 <= zone <= 38:
        return 25800 + zone
    return (32600 if centroid.y >= 0 else 32700) + zone


def calculate_utm_area_m2(geom_4258: BaseGeometry) -> tuple[float, int]:
    """Calcula la superficie proyectada en m² en el huso ETRS89/UTM correspondiente."""
    poly_geom = extract_polygonal_geometry(geom_4258)
    if poly_geom is None:
        return 0.0, get_etrs89_utm_epsg(geom_4258)

    utm_epsg = get_etrs89_utm_epsg(poly_geom)
    geom_utm = reproject_geometry(poly_geom, ETRS89_GEOGRAPHIC_CRS, CRS.from_epsg(utm_epsg))
    return float(geom_utm.area), utm_epsg


def calculate_geodesic_area_m2(geom_4258: BaseGeometry) -> float:
    """Calcula la superficie geodésica en m² sobre el elipsoide GRS80 (ETRS89).

    Se mantiene como método de comprobación cruzada independiente de la proyección UTM.
    """
    poly_geom = extract_polygonal_geometry(geom_4258)
    if poly_geom is None:
        return 0.0

    polygons = [poly_geom] if isinstance(poly_geom, Polygon) else list(poly_geom.geoms)
    total_area_m2 = 0.0
    for poly in polygons:
        if poly.is_empty:
            continue
        oriented = orient(poly, sign=1.0)
        area_m2, _ = GRS80_GEOD.geometry_area_perimeter(oriented)
        total_area_m2 += abs(area_m2)

    return total_area_m2


def extract_polygonal_geometry(geom: BaseGeometry | None) -> Polygon | MultiPolygon | None:
    """Extrae únicamente la parte poligonal de una geometría (descarta puntos y líneas de contacto)."""
    if geom is None or geom.is_empty:
        return None
    if isinstance(geom, Polygon):
        return geom
    if isinstance(geom, MultiPolygon):
        non_empty = [p for p in geom.geoms if not p.is_empty]
        if not non_empty:
            return None
        return non_empty[0] if len(non_empty) == 1 else MultiPolygon(non_empty)
    if isinstance(geom, GeometryCollection):
        polygons: list[Polygon] = []
        for sub in geom.geoms:
            extracted = extract_polygonal_geometry(sub)
            if isinstance(extracted, Polygon):
                polygons.append(extracted)
            elif isinstance(extracted, MultiPolygon):
                polygons.extend(list(extracted.geoms))
        if not polygons:
            return None
        return polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
    return None


def validate_and_prepare_finca(wkt_str: str | None, crs_str: str | None) -> ValidatedGeometry:
    """Valida CRS y geometría WKT, reproyecta a EPSG:4258 y UTM local, y calcula la superficie."""
    errors: list[str] = []
    source_crs: CRS | None = None
    geom_source: Polygon | MultiPolygon | None = None

    try:
        source_crs = parse_crs(crs_str)
    except GeoValidationError as exc:
        errors.append(str(exc))

    try:
        geom_source = parse_and_validate_wkt(wkt_str)
    except GeoValidationError as exc:
        errors.append(str(exc))

    if errors:
        raise GeoValidationError(" ".join(errors))

    assert source_crs is not None and geom_source is not None
    geom_4258 = reproject_to_etrs89(geom_source, source_crs)
    utm_epsg = get_etrs89_utm_epsg(geom_4258)
    geom_utm = reproject_geometry(geom_4258, ETRS89_GEOGRAPHIC_CRS, CRS.from_epsg(utm_epsg))
    if not isinstance(geom_utm, (Polygon, MultiPolygon)):
        raise GeoValidationError("Error al proyectar la geometría poligonal al huso UTM.")

    area_m2 = float(geom_utm.area)
    if area_m2 <= 0:
        raise GeoValidationError("La geometría tiene superficie cero y no define una finca válida.")

    return ValidatedGeometry(
        source_crs=source_crs,
        source_crs_str=crs_str.strip(),  # type: ignore[union-attr]
        utm_epsg=utm_epsg,
        geometry_source=geom_source,
        geometry_4258=geom_4258,
        geometry_utm=geom_utm,
        area_m2=area_m2,
        area_ha=area_m2 / 10_000.0,
    )


def geometry_to_geojson(geom: BaseGeometry) -> dict:
    """Convierte una geometría Shapely (EPSG:4258 / WGS84) en un diccionario GeoJSON."""
    return mapping(geom)
