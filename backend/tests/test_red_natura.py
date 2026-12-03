"""Tests de la capa opcional Red Natura 2000 (MITECO) con mocks HTTP (respx)."""

from __future__ import annotations

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.services.red_natura import RedNaturaClient
from tests.conftest import (
    MOCK_CATASTRO_URL,
    MOCK_RED_NATURA_URL,
    build_catastro_gml,
    build_red_natura_geojson,
)

LOS_PINAREJOS_WKT = (
    "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, "
    "578228.48 4456065.50, 578008.48 4456065.50, "
    "578008.48 4456265.50, 577778.48 4456265.50, "
    "577778.48 4455865.50))"
)


@respx.mock
def test_red_natura_client_parses_geojson_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RED_NATURA_WFS_URL", MOCK_RED_NATURA_URL)
    ring = [(-2.1, 40.2), (-2.0, 40.2), (-2.0, 40.3), (-2.1, 40.3), (-2.1, 40.2)]
    payload = build_red_natura_geojson(
        [("ES4230014", "Serranía de Cuenca", "LIC/ZEC + ZEPA", ring)]
    )
    respx.get(MOCK_RED_NATURA_URL).mock(return_value=httpx.Response(200, json=payload))

    res = RedNaturaClient().fetch_sites_by_bbox(-2.09, 40.24, -2.08, 40.26)

    assert res.estado == "ok"
    assert len(res.espacios) == 1
    assert res.espacios[0].codigo == "ES4230014"
    assert res.espacios[0].nombre == "Serranía de Cuenca"
    assert res.espacios[0].figura == "LIC/ZEC + ZEPA"


@respx.mock
def test_red_natura_client_empty_and_failure_states(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RED_NATURA_WFS_URL", MOCK_RED_NATURA_URL)

    # Sin espacios protegidos -> vacio
    respx.get(MOCK_RED_NATURA_URL).mock(
        return_value=httpx.Response(200, json={"type": "FeatureCollection", "features": []})
    )
    empty_res = RedNaturaClient().fetch_sites_by_bbox(-2.09, 40.24, -2.08, 40.26)
    assert empty_res.estado == "vacio"

    # Error HTTP 503 -> fallida
    respx.get(MOCK_RED_NATURA_URL).mock(return_value=httpx.Response(503, text="Unavailable"))
    err_res = RedNaturaClient().fetch_sites_by_bbox(-2.09, 40.24, -2.08, 40.26)
    assert err_res.estado == "fallida"

    # Timeout -> fallida
    respx.get(MOCK_RED_NATURA_URL).mock(side_effect=httpx.ReadTimeout("timeout"))
    timeout_res = RedNaturaClient(timeout=2.0).fetch_sites_by_bbox(-2.09, 40.24, -2.08, 40.26)
    assert timeout_res.estado == "fallida"


@respx.mock
def test_post_finca_crosses_catastro_and_red_natura(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Con RED_NATURA_ENABLED=true, la finca incluye tanto parcelas como espacios Red Natura 2000."""
    monkeypatch.setenv("RED_NATURA_ENABLED", "true")

    ring = [(-2.1, 40.2), (-2.0, 40.2), (-2.0, 40.3), (-2.1, 40.3), (-2.1, 40.2)]
    respx.get(MOCK_CATASTRO_URL).mock(
        return_value=httpx.Response(200, text=build_catastro_gml([("16255A50900041", 50000.0, ring)]))
    )
    respx.get(MOCK_RED_NATURA_URL).mock(
        return_value=httpx.Response(
            200,
            json=build_red_natura_geojson(
                [("ES4230014", "Serranía de Cuenca", "LIC/ZEC + ZEPA", ring)]
            ),
        )
    )

    resp = client.post(
        "/fincas",
        json={"nombre": "Los Pinarejos", "geometria": LOS_PINAREJOS_WKT, "crs": "EPSG:23030"},
    )
    assert resp.status_code == 201
    data = resp.json()

    capas_by_name = {c["capa"]: c for c in data["capas"]}
    assert capas_by_name["catastro"]["estado"] == "ok"
    assert capas_by_name["red_natura_2000"]["estado"] == "ok"
    assert len(data["red_natura_2000"]) == 1
    assert data["red_natura_2000"][0]["codigo"] == "ES4230014"
    assert data["red_natura_2000"][0]["pct_finca"] == pytest.approx(100.0, abs=0.1)


@respx.mock
def test_red_natura_failure_does_not_block_catastro_or_saving(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Si MITECO falla, la finca se guarda igualmente con catastro ok y red_natura_2000 fallida."""
    monkeypatch.setenv("RED_NATURA_ENABLED", "true")

    ring = [(-2.1, 40.2), (-2.0, 40.2), (-2.0, 40.3), (-2.1, 40.3), (-2.1, 40.2)]
    respx.get(MOCK_CATASTRO_URL).mock(
        return_value=httpx.Response(200, text=build_catastro_gml([("16255A50900041", 50000.0, ring)]))
    )
    respx.get(MOCK_RED_NATURA_URL).mock(side_effect=httpx.ConnectError("MITECO caído"))

    resp = client.post(
        "/fincas",
        json={"nombre": "Los Pinarejos", "geometria": LOS_PINAREJOS_WKT, "crs": "EPSG:23030"},
    )
    assert resp.status_code == 201
    data = resp.json()
    capas_by_name = {c["capa"]: c for c in data["capas"]}
    assert capas_by_name["catastro"]["estado"] == "ok"
    assert capas_by_name["red_natura_2000"]["estado"] == "fallida"
    assert len(data["parcelas"]) == 1
    assert data["red_natura_2000"] == []
