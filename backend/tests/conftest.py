"""Fixtures compartidas y utilidades de mock GML para la suite de tests."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import create_app

MOCK_CATASTRO_URL = "http://mock-catastro.test/INSPIRE/wfsCP.aspx"
MOCK_RED_NATURA_URL = "http://mock-rn2000.test/geoserver/RN2000/ows"


def build_red_natura_geojson(
    sites: list[tuple[str, str, str, list[tuple[float, float]]]],
) -> dict:
    """Construye una FeatureCollection GeoJSON como la del WFS oficial del MITECO."""
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "id_ref": codigo,
                    "nombre": nombre,
                    "desc_figura": figura,
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[lon, lat] for lon, lat in ring]],
                },
            }
            for codigo, nombre, figura, ring in sites
        ],
    }


def build_catastro_gml(
    parcels: list[tuple[str, float, list[tuple[float, float]]]],
) -> str:
    """Construye un XML FeatureCollection INSPIRE realista con coordenadas (lat, lon).

    Cada elemento de `parcels` es `(refcat, area_m2, [(lon, lat), ...])`.
    En el XML generado las coordenadas se escriben invertidas `(lat lon)` tal como
    las sirve el servicio WFS real del Catastro en EPSG::4258.
    """
    members: list[str] = []
    for idx, (refcat, area_m2, ring_lon_lat) in enumerate(parcels, start=1):
        pos_list = " ".join(f"{lat:.8f} {lon:.8f}" for lon, lat in ring_lon_lat)
        members.append(
            f"""
            <wfs:member>
              <cp:CadastralParcel gml:id="ES.SDGC.CP.{refcat}">
                <cp:areaValue uom="m2">{area_m2}</cp:areaValue>
                <cp:geometry>
                  <gml:MultiSurface gml:id="MS.{idx}" srsName="urn:ogc:def:crs:EPSG::4258">
                    <gml:surfaceMember>
                      <gml:Surface gml:id="S.{idx}">
                        <gml:patches>
                          <gml:PolygonPatch>
                            <gml:exterior>
                              <gml:LinearRing>
                                <gml:posList>{pos_list}</gml:posList>
                              </gml:LinearRing>
                            </gml:exterior>
                          </gml:PolygonPatch>
                        </gml:patches>
                      </gml:Surface>
                    </gml:surfaceMember>
                  </gml:MultiSurface>
                </cp:geometry>
                <cp:nationalCadastralReference>{refcat}</cp:nationalCadastralReference>
              </cp:CadastralParcel>
            </wfs:member>
            """
        )

    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <wfs:FeatureCollection
        xmlns:wfs="http://www.opengis.net/wfs/2.0"
        xmlns:gml="http://www.opengis.net/gml/3.2"
        xmlns:cp="http://inspire.ec.europa.eu/schemas/cp/4.0">
      {''.join(members)}
    </wfs:FeatureCollection>
    """


def build_exception_report(message: str) -> str:
    """Construye un ExceptionReport OWS tal como lo devuelve el Catastro con HTTP 200."""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">
      <ows:Exception exceptionCode="NoApplicableCode">
        <ows:ExceptionText>{message}</ows:ExceptionText>
      </ows:Exception>
    </ows:ExceptionReport>
    """


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    """Cliente de pruebas FastAPI con SQLite en memoria y servicios WFS simulados."""
    monkeypatch.setenv("CATASTRO_WFS_URL", MOCK_CATASTRO_URL)
    monkeypatch.setenv("RED_NATURA_WFS_URL", MOCK_RED_NATURA_URL)
    monkeypatch.setenv("RED_NATURA_ENABLED", "false")

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    app = create_app(init_database=False)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    Base.metadata.drop_all(bind=engine)
    engine.dispose()
