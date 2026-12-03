"""Tests del cliente WFS del Catastro y del parser GML usando mocks HTTP (respx)."""

from __future__ import annotations

import httpx
import pytest
import respx

from app.services.catastro import CatastroClient, parse_catastro_xml
from tests.conftest import MOCK_CATASTRO_URL, build_catastro_gml, build_exception_report


@respx.mock
def test_fetch_parcels_by_bbox_sends_lat_lon_order_and_inverts_poslist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Comprueba el orden LAT,LON en el parámetro bbox y la inversión (lat, lon) -> (lon, lat)."""
    monkeypatch.setenv("CATASTRO_WFS_URL", MOCK_CATASTRO_URL)

    square_lon_lat = [
        (-2.086, 40.248),
        (-2.084, 40.248),
        (-2.084, 40.250),
        (-2.086, 40.250),
        (-2.086, 40.248),
    ]
    gml = build_catastro_gml([("16255A50900041", 37800.0, square_lon_lat)])
    route = respx.get(MOCK_CATASTRO_URL).mock(return_value=httpx.Response(200, text=gml))

    client = CatastroClient()
    result = client.fetch_parcels_by_bbox(-2.087, 40.247, -2.081, 40.251)

    assert route.called
    sent_params = dict(route.calls.last.request.url.params)
    assert sent_params["srsname"] == "EPSG::4258"
    assert sent_params["typenames"] == "cp:CadastralParcel"
    # El bbox enviado debe ir en orden LAT_MIN,LON_MIN,LAT_MAX,LON_MAX
    lat_min, lon_min, lat_max, lon_max = [float(v) for v in sent_params["bbox"].split(",")]
    assert lat_min == pytest.approx(40.247)
    assert lon_min == pytest.approx(-2.087)
    assert lat_max == pytest.approx(40.251)
    assert lon_max == pytest.approx(-2.081)

    assert result.estado == "ok"
    assert result.motivo is None
    assert len(result.parcelas) == 1
    parcel = result.parcelas[0]
    assert parcel.refcat == "16255A50900041"
    assert parcel.area_catastro_m2 == 37800.0
    # Verificar que en Shapely las coordenadas están ya en (lon, lat)
    minx, miny, maxx, maxy = parcel.geometry_4258.bounds
    assert minx == pytest.approx(-2.086)
    assert miny == pytest.approx(40.248)
    assert maxx == pytest.approx(-2.084)
    assert maxy == pytest.approx(40.250)


@respx.mock
def test_fetch_parcel_by_refcat_uses_stored_query(monkeypatch: pytest.MonkeyPatch) -> None:
    """fetch_parcel_by_refcat consulta el StoredQuery GetParcel con la referencia indicada."""
    monkeypatch.setenv("CATASTRO_WFS_URL", MOCK_CATASTRO_URL)
    ring = [(-7.62, 42.93), (-7.619, 42.93), (-7.619, 42.931), (-7.62, 42.931), (-7.62, 42.93)]
    gml = build_catastro_gml([("27023A14100219", 18409.0, ring)])
    route = respx.get(MOCK_CATASTRO_URL).mock(return_value=httpx.Response(200, text=gml))

    result = CatastroClient().fetch_parcel_by_refcat("27023A14100219")

    assert route.called
    params = dict(route.calls.last.request.url.params)
    assert params["STOREDQUERIE_ID"] == "GetParcel"
    assert params["refcat"] == "27023A14100219"
    assert result.estado == "ok"
    assert result.parcelas[0].area_catastro_m2 == 18409.0


@respx.mock
def test_exception_report_no_records_founded_is_vacio(monkeypatch: pytest.MonkeyPatch) -> None:
    """ExceptionReport con «No records founded» y HTTP 200 debe clasificarse como vacio."""
    monkeypatch.setenv("CATASTRO_WFS_URL", MOCK_CATASTRO_URL)
    xml = build_exception_report("No records founded")
    respx.get(MOCK_CATASTRO_URL).mock(return_value=httpx.Response(200, text=xml))

    result = CatastroClient().fetch_parcels_by_bbox(-2.0, 40.0, -1.9, 40.1)

    assert result.estado == "vacio"
    assert result.parcelas == []
    assert result.motivo is not None


@respx.mock
def test_other_exception_report_with_http_200_is_fallida(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cualquier otro ExceptionReport con HTTP 200 debe clasificarse como fallida."""
    monkeypatch.setenv("CATASTRO_WFS_URL", MOCK_CATASTRO_URL)
    xml = build_exception_report("Bounding box exceeds maximum allowed area (1 km2)")
    respx.get(MOCK_CATASTRO_URL).mock(return_value=httpx.Response(200, text=xml))

    result = CatastroClient().fetch_parcels_by_bbox(-2.0, 40.0, -1.0, 41.0)

    assert result.estado == "fallida"
    assert result.parcelas == []
    assert "exceeds maximum allowed area" in (result.motivo or "")


@respx.mock
@pytest.mark.parametrize(
    "mock_response",
    [
        httpx.Response(500, text="Internal Server Error"),
        httpx.Response(503, text="Service Unavailable"),
        httpx.Response(200, text="<html><body>Mantenimiento del Catastro</body></html>"),
        httpx.Response(200, text=""),
    ],
)
def test_non_200_or_non_xml_responses_are_fallida(
    monkeypatch: pytest.MonkeyPatch,
    mock_response: httpx.Response,
) -> None:
    """Errores HTTP, HTML de mantenimiento o respuestas vacías se clasifican como fallida."""
    monkeypatch.setenv("CATASTRO_WFS_URL", MOCK_CATASTRO_URL)
    respx.get(MOCK_CATASTRO_URL).mock(return_value=mock_response)

    result = CatastroClient().fetch_parcels_by_bbox(-2.0, 40.0, -1.9, 40.1)

    assert result.estado == "fallida"
    assert result.parcelas == []
    assert result.motivo


@respx.mock
def test_timeout_and_connection_error_are_fallida(monkeypatch: pytest.MonkeyPatch) -> None:
    """Timeouts y errores de red se capturan devolviendo estado fallida sin lanzar excepción."""
    monkeypatch.setenv("CATASTRO_WFS_URL", MOCK_CATASTRO_URL)

    respx.get(MOCK_CATASTRO_URL).mock(side_effect=httpx.ReadTimeout("timed out"))
    timeout_res = CatastroClient(timeout=2.0).fetch_parcels_by_bbox(-2.0, 40.0, -1.9, 40.1)
    assert timeout_res.estado == "fallida"
    assert "Tiempo de espera" in (timeout_res.motivo or "")

    respx.get(MOCK_CATASTRO_URL).mock(side_effect=httpx.ConnectError("connection refused"))
    conn_res = CatastroClient(timeout=2.0).fetch_parcels_by_bbox(-2.0, 40.0, -1.9, 40.1)
    assert conn_res.estado == "fallida"
    assert "Error de conexión" in (conn_res.motivo or "")


def test_parse_catastro_xml_supports_interior_holes() -> None:
    """El parser GML conserva huecos interiores (gml:interior) de una parcela."""
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <wfs:FeatureCollection
        xmlns:wfs="http://www.opengis.net/wfs/2.0"
        xmlns:gml="http://www.opengis.net/gml/3.2"
        xmlns:cp="http://inspire.ec.europa.eu/schemas/cp/4.0">
      <wfs:member>
        <cp:CadastralParcel gml:id="P1">
          <cp:areaValue uom="m2">1000</cp:areaValue>
          <cp:geometry>
            <gml:PolygonPatch>
              <gml:exterior>
                <gml:LinearRing>
                  <gml:posList>40.0 -2.1 40.0 -2.0 40.1 -2.0 40.1 -2.1 40.0 -2.1</gml:posList>
                </gml:LinearRing>
              </gml:exterior>
              <gml:interior>
                <gml:LinearRing>
                  <gml:posList>40.03 -2.07 40.03 -2.03 40.07 -2.03 40.07 -2.07 40.03 -2.07</gml:posList>
                </gml:LinearRing>
              </gml:interior>
            </gml:PolygonPatch>
          </cp:geometry>
          <cp:nationalCadastralReference>16255A00000001</cp:nationalCadastralReference>
        </cp:CadastralParcel>
      </wfs:member>
    </wfs:FeatureCollection>
    """
    result = parse_catastro_xml(xml.encode("utf-8"))
    assert result.estado == "ok"
    assert len(result.parcelas) == 1
    assert len(result.parcelas[0].geometry_4258.interiors) == 1
