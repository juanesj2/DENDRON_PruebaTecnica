"""Tests de integración de la API REST (POST /fincas, GET /fincas, GET /fincas/{id})."""

from __future__ import annotations

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pyproj import CRS
from shapely.geometry import Polygon

from app.services.geo import ETRS89_GEOGRAPHIC_CRS, reproject_geometry
from tests.conftest import MOCK_CATASTRO_URL, build_catastro_gml, build_exception_report

LOS_PINAREJOS_WKT = (
    "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, "
    "578228.48 4456065.50, 578008.48 4456065.50, "
    "578008.48 4456265.50, 577778.48 4456265.50, "
    "577778.48 4455865.50))"
)


def _utm30_ed50_ring_to_4258(coords_ed50: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Convierte un anillo en EPSG:23030 a vértices (lon, lat) en EPSG:4258 para mocks GML."""
    poly_4258 = reproject_geometry(Polygon(coords_ed50), CRS.from_epsg(23030), ETRS89_GEOGRAPHIC_CRS)
    return list(poly_4258.exterior.coords)


def test_healthcheck(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@respx.mock
def test_post_get_fincas_clips_parcels_and_excludes_bbox_corner(client: TestClient) -> None:
    """POST /fincas recorta las parcelas a la forma en L y descarta las que solo tocan el BBOX."""
    # Parcela 1: brazo superior completo de la L (230 m x 200 m = 46 000 m²), 100% dentro de la finca
    p1_ed50 = [
        (577778.48, 4456065.50),
        (578008.48, 4456065.50),
        (578008.48, 4456265.50),
        (577778.48, 4456265.50),
        (577778.48, 4456065.50),
    ]
    # Parcela 2: cubre todo el brazo inferior (450 m x 200 m = 90 000 m²) y se extiende otros 450 m x 200 m al sur
    # (180 000 m² en total, por lo que entra exactamente el 50% de la parcela)
    p2_ed50 = [
        (577778.48, 4455665.50),
        (578228.48, 4455665.50),
        (578228.48, 4456065.50),
        (577778.48, 4456065.50),
        (577778.48, 4455665.50),
    ]
    # Parcela 3: cae en la esquina superior derecha vacía del BBOX (fuera de la L) -> debe descartarse
    p3_outside_ed50 = [
        (578050.00, 4456100.00),
        (578220.00, 4456100.00),
        (578220.00, 4456250.00),
        (578050.00, 4456250.00),
        (578050.00, 4456100.00),
    ]

    gml = build_catastro_gml(
        [
            ("16255A00000001", 46000.0, _utm30_ed50_ring_to_4258(p1_ed50)),
            ("16255A00000002", 180000.0, _utm30_ed50_ring_to_4258(p2_ed50)),
            ("16255A00000999", 25500.0, _utm30_ed50_ring_to_4258(p3_outside_ed50)),
        ]
    )
    respx.get(MOCK_CATASTRO_URL).mock(return_value=httpx.Response(200, text=gml))

    resp = client.post(
        "/fincas",
        json={
            "nombre": "Los Pinarejos",
            "geometria": LOS_PINAREJOS_WKT,
            "crs": "EPSG:23030",
        },
    )
    assert resp.status_code == 201
    data = resp.json()

    assert data["id"] == 1
    assert data["nombre"] == "Los Pinarejos"
    assert data["superficie_ha"] == pytest.approx(13.6, abs=0.001)
    assert data["capas"] == [{"capa": "catastro", "estado": "ok", "motivo": None}]
    assert data["geometria_geojson"]["type"] == "Polygon"

    # Solo deben quedar 2 parcelas (la 3ª se descarta por caer fuera de la L)
    assert len(data["parcelas"]) == 2
    by_ref = {p["refcat"]: p for p in data["parcelas"]}
    assert set(by_ref.keys()) == {"16255A00000001", "16255A00000002"}

    assert by_ref["16255A00000001"]["ha_dentro"] == pytest.approx(4.6, abs=0.001)
    assert by_ref["16255A00000001"]["pct_parcela"] == pytest.approx(100.0, abs=0.05)

    assert by_ref["16255A00000002"]["ha_dentro"] == pytest.approx(9.0, abs=0.001)
    assert by_ref["16255A00000002"]["pct_parcela"] == pytest.approx(50.0, abs=0.1)

    total_pct_finca = sum(p["pct_finca"] for p in data["parcelas"])
    assert total_pct_finca == pytest.approx(100.0, abs=0.05)

    # Comprobar GET /fincas
    list_resp = client.get("/fincas")
    assert list_resp.status_code == 200
    assert list_resp.json() == [
        {"id": 1, "nombre": "Los Pinarejos", "superficie_ha": data["superficie_ha"]}
    ]

    # Comprobar GET /fincas/{id}
    detail_resp = client.get("/fincas/1")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["id"] == 1
    assert len(detail_resp.json()["parcelas"]) == 2


@respx.mock
def test_post_finca_in_canary_islands_epsg4326(client: TestClient) -> None:
    """La API funciona con cualquier finca de España y cualquier CRS (ej. Tenerife en EPSG:4326)."""
    finca_tenerife = (
        "POLYGON ((-16.40 28.44, -16.39 28.44, -16.39 28.45, -16.40 28.45, -16.40 28.44))"
    )
    parcel_ring = [
        (-16.40, 28.44),
        (-16.39, 28.44),
        (-16.39, 28.45),
        (-16.40, 28.45),
        (-16.40, 28.44),
    ]
    gml = build_catastro_gml([("38043A01700438", 1085000.0, parcel_ring)])
    respx.get(MOCK_CATASTRO_URL).mock(return_value=httpx.Response(200, text=gml))

    resp = client.post(
        "/fincas",
        json={"nombre": "Monte Tenerife", "geometria": finca_tenerife, "crs": "EPSG:4326"},
    )
    assert resp.status_code == 201
    data = resp.json()
    # Un cuadrado de 0.01° x 0.01° en latitud 28.44° mide ~980 m x 1108 m ≈ 108.5 ha
    assert 105.0 < data["superficie_ha"] < 112.0
    assert data["capas"][0]["estado"] == "ok"
    assert len(data["parcelas"]) == 1


@respx.mock
def test_post_finca_when_catastro_returns_vacio_saves_finca(client: TestClient) -> None:
    """Si el Catastro devuelve «No records founded», la finca se guarda con capa en estado vacio."""
    xml = build_exception_report("No records founded")
    respx.get(MOCK_CATASTRO_URL).mock(return_value=httpx.Response(200, text=xml))

    resp = client.post(
        "/fincas",
        json={
            "nombre": "Zona sin parcelas",
            "geometria": LOS_PINAREJOS_WKT,
            "crs": "EPSG:23030",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["superficie_ha"] == pytest.approx(13.6, abs=0.001)
    assert data["parcelas"] == []
    assert data["capas"][0]["capa"] == "catastro"
    assert data["capas"][0]["estado"] == "vacio"
    assert data["capas"][0]["motivo"]

    # Confirmar persistencia
    assert len(client.get("/fincas").json()) == 1


@respx.mock
@pytest.mark.parametrize(
    "catastro_side_effect",
    [
        httpx.Response(500, text="Server Error"),
        httpx.Response(200, text="<html>Error temporal</html>"),
        httpx.Response(200, text=build_exception_report("Internal WFS failure")),
        httpx.ReadTimeout("timeout simulado"),
        httpx.ConnectError("servicio caido"),
    ],
)
def test_post_finca_when_catastro_fails_still_saves_with_fallida(
    client: TestClient,
    catastro_side_effect: httpx.Response | Exception,
) -> None:
    """Si el Catastro falla, la finca debe guardarse igualmente con la capa catastro fallida."""
    if isinstance(catastro_side_effect, Exception):
        respx.get(MOCK_CATASTRO_URL).mock(side_effect=catastro_side_effect)
    else:
        respx.get(MOCK_CATASTRO_URL).mock(return_value=catastro_side_effect)

    resp = client.post(
        "/fincas",
        json={
            "nombre": "Finca con Catastro caído",
            "geometria": LOS_PINAREJOS_WKT,
            "crs": "EPSG:23030",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["id"] == 1
    assert data["superficie_ha"] == pytest.approx(13.6, abs=0.001)
    assert data["parcelas"] == []
    assert len(data["capas"]) == 1
    assert data["capas"][0]["capa"] == "catastro"
    assert data["capas"][0]["estado"] == "fallida"
    assert data["capas"][0]["motivo"]

    # Confirmar que se recuperó correctamente desde la base de datos
    stored = client.get(f"/fincas/{data['id']}")
    assert stored.status_code == 200
    assert stored.json()["capas"][0]["estado"] == "fallida"


@pytest.mark.parametrize(
    "payload",
    [
        {"nombre": "", "geometria": LOS_PINAREJOS_WKT, "crs": "EPSG:23030"},
        {"nombre": "Sin CRS", "geometria": LOS_PINAREJOS_WKT, "crs": None},
        {"nombre": "CRS inválido", "geometria": LOS_PINAREJOS_WKT, "crs": "EPSG:00000"},
        {"nombre": "WKT roto", "geometria": "POLYGON ((0 0, 1 1))", "crs": "EPSG:4326"},
        {
            "nombre": "Auto-intersección",
            "geometria": "POLYGON ((578000 4456000, 578300 4456300, 578300 4456000, 578000 4456300, 578000 4456000))",
            "crs": "EPSG:23030",
        },
    ],
)
def test_post_finca_invalid_inputs_return_4xx_with_string_detail_and_do_not_save(
    client: TestClient,
    payload: dict,
) -> None:
    """Entradas inválidas devuelven 4xx con {"detail": "mensaje"} legible y no guardan nada."""
    resp = client.post("/fincas", json=payload)
    assert 400 <= resp.status_code < 500
    body = resp.json()
    assert "detail" in body
    assert isinstance(body["detail"], str)
    assert len(body["detail"]) > 10

    # No se debe haber guardado ninguna finca inválida
    assert client.get("/fincas").json() == []


def test_post_finca_malformed_json_returns_readable_detail(client: TestClient) -> None:
    """Incluso con JSON mal formado, el manejador devuelve {"detail": "mensaje"} como texto."""
    resp = client.post(
        "/fincas",
        content=b"{nombre: roto",
        headers={"Content-Type": "application/json"},
    )
    assert 400 <= resp.status_code < 500
    body = resp.json()
    assert isinstance(body["detail"], str)


def test_get_nonexistent_finca_returns_404(client: TestClient) -> None:
    resp = client.get("/fincas/9999")
    assert resp.status_code == 404
    assert isinstance(resp.json()["detail"], str)


@respx.mock
def test_delete_finca_removes_record_and_returns_204(client: TestClient) -> None:
    """DELETE /fincas/{id} borra la finca y devuelve 204; después GET devuelve 404."""
    xml = build_exception_report("No records founded")
    respx.get(MOCK_CATASTRO_URL).mock(return_value=httpx.Response(200, text=xml))

    created = client.post(
        "/fincas",
        json={"nombre": "Finca temporal", "geometria": LOS_PINAREJOS_WKT, "crs": "EPSG:23030"},
    )
    assert created.status_code == 201
    finca_id = created.json()["id"]

    delete_resp = client.delete(f"/fincas/{finca_id}")
    assert delete_resp.status_code == 204
    assert client.get(f"/fincas/{finca_id}").status_code == 404
    assert client.get("/fincas").json() == []


def test_delete_nonexistent_finca_returns_404(client: TestClient) -> None:
    resp = client.delete("/fincas/9999")
    assert resp.status_code == 404
    assert isinstance(resp.json()["detail"], str)


@respx.mock
def test_post_finca_in_background_mode_completes_analysis(client: TestClient) -> None:
    """POST /fincas?background=true devuelve estado pendiente y completa el cruce en segundo plano."""
    ring = [(-2.1, 40.2), (-2.0, 40.2), (-2.0, 40.3), (-2.1, 40.3), (-2.1, 40.2)]
    respx.get(MOCK_CATASTRO_URL).mock(
        return_value=httpx.Response(200, text=build_catastro_gml([("16255A50900041", 50000.0, ring)]))
    )

    resp = client.post(
        "/fincas?background=true",
        json={"nombre": "Finca asíncrona", "geometria": LOS_PINAREJOS_WKT, "crs": "EPSG:23030"},
    )
    assert resp.status_code == 201
    initial = resp.json()
    assert initial["superficie_ha"] == pytest.approx(13.6, abs=0.001)
    assert initial["capas"][0]["estado"] == "pendiente"

    # En Starlette TestClient, las BackgroundTasks se ejecutan antes de devolver control al caller;
    # al consultar GET /fincas/{id} ya debe reflejar el análisis completado.
    final_resp = client.get(f"/fincas/{initial['id']}")
    assert final_resp.status_code == 200
    final_data = final_resp.json()
    assert final_data["capas"][0]["estado"] == "ok"
    assert len(final_data["parcelas"]) == 1
