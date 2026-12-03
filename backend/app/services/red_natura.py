"""Cliente WFS oficial del MITECO (IEPNB) para cruzar fincas con Red Natura 2000."""

from __future__ import annotations

from dataclasses import dataclass

import httpx
from shapely.geometry import MultiPolygon, Polygon, shape

from app.config import get_settings
from app.services.catastro import EstadoCapa
from app.services.geo import extract_polygonal_geometry


@dataclass(frozen=True)
class RedNaturaSite:
    """Espacio protegido Red Natura 2000 (LIC/ZEC/ZEPA) devuelto por el WFS del MITECO."""

    codigo: str
    nombre: str
    figura: str
    geometry_4258: Polygon | MultiPolygon


@dataclass(frozen=True)
class RedNaturaResult:
    """Resultado clasificado de la consulta WFS de Red Natura 2000."""

    estado: EstadoCapa
    motivo: str | None
    espacios: list[RedNaturaSite]


def parse_red_natura_geojson(data: object) -> RedNaturaResult:
    """Interpreta una FeatureCollection GeoJSON devuelta por el GeoServer del MITECO."""
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        return RedNaturaResult(
            estado="fallida",
            motivo="La respuesta de Red Natura 2000 no es una FeatureCollection GeoJSON válida.",
            espacios=[],
        )

    features = data.get("features")
    if not isinstance(features, list):
        return RedNaturaResult(
            estado="fallida",
            motivo="La respuesta GeoJSON de Red Natura 2000 no contiene una lista de entidades.",
            espacios=[],
        )

    espacios: list[RedNaturaSite] = []
    for feat in features:
        if not isinstance(feat, dict):
            continue
        raw_geom = feat.get("geometry")
        props = feat.get("properties") or {}
        if not raw_geom or not isinstance(props, dict):
            continue

        try:
            geom = extract_polygonal_geometry(shape(raw_geom))
        except (TypeError, ValueError, KeyError):
            continue
        if geom is None:
            continue

        codigo = str(
            props.get("id_ref")
            or props.get("id_ref_es")
            or props.get("sitecode")
            or props.get("id_espacio_proteg")
            or "SIN_CODIGO"
        ).strip()
        nombre = str(
            props.get("nombre")
            or props.get("sitename")
            or "Espacio Red Natura 2000"
        ).strip()
        figura = str(
            props.get("desc_figura")
            or props.get("nombre_figura_proteccion_pda")
            or props.get("figura")
            or "Red Natura 2000"
        ).strip()

        espacios.append(
            RedNaturaSite(
                codigo=codigo,
                nombre=nombre,
                figura=figura,
                geometry_4258=geom,
            )
        )

    if not espacios:
        return RedNaturaResult(
            estado="vacio",
            motivo="La finca no intersecta con ningún espacio protegido de la Red Natura 2000.",
            espacios=[],
        )

    return RedNaturaResult(estado="ok", motivo=None, espacios=espacios)


class RedNaturaClient:
    """Cliente HTTP para el servicio WFS de Red Natura 2000 del IEPNB (MITECO)."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = base_url or settings.red_natura_wfs_url
        self.timeout = timeout if timeout is not None else settings.red_natura_timeout_seconds
        self._http_client = http_client

    def fetch_sites_by_bbox(
        self,
        min_lon: float,
        min_lat: float,
        max_lon: float,
        max_lat: float,
    ) -> RedNaturaResult:
        """Consulta los espacios Red Natura 2000 que tocan el rectángulo dado (CRS:84)."""
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "RN2000:rn2000",
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
            "bbox": f"{min_lon:.8f},{min_lat:.8f},{max_lon:.8f},{max_lat:.8f},CRS:84",
        }
        try:
            if self._http_client is not None:
                response = self._http_client.get(self.base_url, params=params, timeout=self.timeout)
            else:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    response = client.get(self.base_url, params=params)
        except httpx.TimeoutException:
            return RedNaturaResult(
                estado="fallida",
                motivo=f"Tiempo de espera agotado ({self.timeout:.0f} s) al consultar Red Natura 2000.",
                espacios=[],
            )
        except httpx.RequestError as exc:
            return RedNaturaResult(
                estado="fallida",
                motivo=f"Error de conexión con el servicio de Red Natura 2000 (MITECO): {exc}",
                espacios=[],
            )

        if response.status_code != 200:
            return RedNaturaResult(
                estado="fallida",
                motivo=f"El servicio de Red Natura 2000 respondió con código HTTP {response.status_code}.",
                espacios=[],
            )

        try:
            payload = response.json()
        except ValueError:
            return RedNaturaResult(
                estado="fallida",
                motivo="La respuesta de Red Natura 2000 no es un JSON válido.",
                espacios=[],
            )

        return parse_red_natura_geojson(payload)
