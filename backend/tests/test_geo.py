"""Tests unitarios del motor geoespacial (CRS, validación, reproyección y superficies)."""

from __future__ import annotations

import pytest
from pyproj import Geod
from shapely.geometry import Point, Polygon

from app.services.geo import (
    GeoValidationError,
    calculate_geodesic_area_m2,
    get_etrs89_utm_epsg,
    validate_and_prepare_finca,
)

LOS_PINAREJOS_WKT = (
    "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, "
    "578228.48 4456065.50, 578008.48 4456065.50, "
    "578008.48 4456265.50, 577778.48 4456265.50, "
    "577778.48 4455865.50))"
)

BOWTIE_WKT = (
    "POLYGON ((578000 4456000, 578300 4456300, "
    "578300 4456000, 578000 4456300, "
    "578000 4456000))"
)


def test_reprojection_ed50_to_etrs89_avoids_datum_shift() -> None:
    """Reproyectar ED50 (EPSG:23030) a ETRS89 corrige el desplazamiento de ~235 m."""
    en_ed50 = validate_and_prepare_finca(LOS_PINAREJOS_WKT, "EPSG:23030")
    si_fuera_etrs89 = validate_and_prepare_finca(LOS_PINAREJOS_WKT, "EPSG:25830")

    geod = Geod(ellps="GRS80")
    _, _, distancia_m = geod.inv(
        en_ed50.geometry_4258.centroid.x,
        en_ed50.geometry_4258.centroid.y,
        si_fuera_etrs89.geometry_4258.centroid.x,
        si_fuera_etrs89.geometry_4258.centroid.y,
    )

    assert 220.0 < distancia_m < 250.0
    assert en_ed50.utm_epsg == 25830
    assert round(en_ed50.area_ha, 4) == 13.6


@pytest.mark.parametrize(
    ("lon", "lat", "expected_epsg"),
    [
        (-16.39, 28.44, 25828),  # Tenerife -> huso 28
        (-7.62, 42.93, 25829),   # Lugo -> huso 29
        (-2.08, 40.25, 25830),   # Cuenca -> huso 30
        (2.17, 41.38, 25831),    # Barcelona -> huso 31
    ],
)
def test_dynamic_utm_zone_selection_across_spain(
    lon: float,
    lat: float,
    expected_epsg: int,
) -> None:
    """El motor selecciona automáticamente el huso ETRS89/UTM correcto en toda España."""
    assert get_etrs89_utm_epsg(Point(lon, lat)) == expected_epsg


def test_geodesic_area_subtracts_interior_holes() -> None:
    """El cálculo geodésico sobre GRS80 resta correctamente el área de los huecos."""
    outer = Polygon([(-2.1, 40.2), (-2.0, 40.2), (-2.0, 40.3), (-2.1, 40.3)])
    hole = Polygon([(-2.07, 40.23), (-2.03, 40.23), (-2.03, 40.27), (-2.07, 40.27)])
    with_hole = Polygon(outer.exterior.coords, [hole.exterior.coords])

    expected = calculate_geodesic_area_m2(outer) - calculate_geodesic_area_m2(hole)
    actual = calculate_geodesic_area_m2(with_hole)

    assert actual == pytest.approx(expected, abs=1e-4)


def test_rejects_missing_crs() -> None:
    """Sin CRS indicado se rechaza la finca sin asumir ninguno."""
    with pytest.raises(GeoValidationError, match="sistema de coordenadas"):
        validate_and_prepare_finca(LOS_PINAREJOS_WKT, None)

    with pytest.raises(GeoValidationError, match="sistema de coordenadas"):
        validate_and_prepare_finca(LOS_PINAREJOS_WKT, "   ")


def test_rejects_unknown_crs() -> None:
    """Un código CRS inexistente se rechaza con un mensaje claro."""
    with pytest.raises(GeoValidationError, match="no es válido"):
        validate_and_prepare_finca(LOS_PINAREJOS_WKT, "EPSG:999999")


def test_rejects_self_intersecting_geometry_without_repairing() -> None:
    """Una geometría con auto-intersección se rechaza explicando el motivo."""
    with pytest.raises(GeoValidationError, match="se cruza consigo mismo"):
        validate_and_prepare_finca(BOWTIE_WKT, "EPSG:23030")


def test_rejects_doubtful_finca_reporting_both_missing_crs_and_invalid_geometry() -> None:
    """Cuando faltan CRS y además la geometría es inválida, informa de ambos problemas."""
    with pytest.raises(GeoValidationError) as exc_info:
        validate_and_prepare_finca(BOWTIE_WKT, None)

    msg = str(exc_info.value)
    assert "sistema de coordenadas" in msg
    assert "se cruza consigo mismo" in msg


@pytest.mark.parametrize(
    "bad_wkt",
    [
        "",
        "NO ES UN WKT",
        "POINT (-2.08 40.25)",
        "LINESTRING (-2.08 40.25, -2.07 40.26)",
        "POLYGON EMPTY",
    ],
)
def test_rejects_invalid_or_non_polygonal_wkt(bad_wkt: str) -> None:
    """Solo se aceptan polígonos WKT válidos y no vacíos."""
    with pytest.raises(GeoValidationError):
        validate_and_prepare_finca(bad_wkt, "EPSG:4326")


def test_rejects_projected_meters_labeled_as_geographic_crs() -> None:
    """Detecta si el usuario pasa metros UTM indicando por error EPSG:4326."""
    with pytest.raises(GeoValidationError, match="rango geográfico"):
        validate_and_prepare_finca(LOS_PINAREJOS_WKT, "EPSG:4326")
