"""Cliente WFS INSPIRE del Catastro español y parser GML tolerante a fallos."""

from __future__ import annotations

import xml.etree.ElementTree as stdlib_ET
from dataclasses import dataclass
from typing import Literal

import defusedxml.ElementTree as DefusedET
import httpx
from defusedxml import DefusedXmlException
from shapely.geometry import MultiPolygon, Polygon

from app.config import get_settings

EstadoCapa = Literal["ok", "vacio", "fallida"]


@dataclass(frozen=True)
class CatastroParcel:
    """Parcela catastral extraída de la respuesta GML del servicio WFS."""

    refcat: str
    area_catastro_m2: float | None
    geometry_4258: Polygon | MultiPolygon


@dataclass(frozen=True)
class CatastroResult:
    """Resultado clasificado de una consulta al servicio WFS del Catastro."""

    estado: EstadoCapa
    motivo: str | None
    parcelas: list[CatastroParcel]


def _local_name(tag: str) -> str:
    """Devuelve el nombre local de una etiqueta XML sin el prefijo de namespace."""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _find_first_by_local(element: stdlib_ET.Element, local_name: str) -> stdlib_ET.Element | None:
    """Busca el primer descendiente cuyo nombre local coincida."""
    for child in element.iter():
        if _local_name(child.tag) == local_name:
            return child
    return None


def _find_all_by_local(element: stdlib_ET.Element, local_name: str) -> list[stdlib_ET.Element]:
    """Busca todos los descendientes cuyo nombre local coincida."""
    return [child for child in element.iter() if _local_name(child.tag) == local_name]


def _parse_pos_list(pos_list_text: str) -> list[tuple[float, float]]:
    """Convierte un gml:posList en pares (lat, lon) a coordenadas (lon, lat) para Shapely."""
    tokens = pos_list_text.split()
    if len(tokens) < 6 or len(tokens) % 2 != 0:
        raise ValueError(f"gml:posList inválido (número de valores: {len(tokens)}).")

    coords: list[tuple[float, float]] = []
    for i in range(0, len(tokens), 2):
        lat = float(tokens[i])
        lon = float(tokens[i + 1])
        # El Catastro con EPSG::4258 devuelve latitud primero y longitud después;
        # Shapely y GeoJSON trabajan en orden (longitud, latitud).
        coords.append((lon, lat))

    if coords[0] != coords[-1]:
        coords.append(coords[0])

    return coords


def _parse_polygon_element(poly_elem: stdlib_ET.Element) -> Polygon | None:
    """Extrae un Polygon (anillo exterior y posibles huecos interiores) de un nodo GML."""
    exterior_elem = _find_first_by_local(poly_elem, "exterior")
    if exterior_elem is None:
        return None
    ext_pos_list = _find_first_by_local(exterior_elem, "posList")
    if ext_pos_list is None or not ext_pos_list.text:
        return None

    exterior_coords = _parse_pos_list(ext_pos_list.text)

    interiors: list[list[tuple[float, float]]] = []
    for interior_elem in _find_all_by_local(poly_elem, "interior"):
        int_pos_list = _find_first_by_local(interior_elem, "posList")
        if int_pos_list is not None and int_pos_list.text:
            interiors.append(_parse_pos_list(int_pos_list.text))

    return Polygon(exterior_coords, interiors)


def _parse_parcel_geometry(parcel_elem: stdlib_ET.Element) -> Polygon | MultiPolygon | None:
    """Extrae la geometría poligonal (Polygon o MultiPolygon) de un cp:CadastralParcel."""
    geom_elem = _find_first_by_local(parcel_elem, "geometry")
    search_root = geom_elem if geom_elem is not None else parcel_elem

    # INSPIRE suele usar gml:MultiSurface -> gml:Surface -> gml:patches -> gml:PolygonPatch,
    # aunque algunas respuestas GML usan directamente gml:Polygon.
    poly_nodes = _find_all_by_local(search_root, "PolygonPatch")
    if not poly_nodes:
        poly_nodes = _find_all_by_local(search_root, "Polygon")

    polygons: list[Polygon] = []
    for node in poly_nodes:
        poly = _parse_polygon_element(node)
        if poly is not None and not poly.is_empty:
            polygons.append(poly)

    if not polygons:
        # Último recurso si hubiera un gml:posList directo sin contenedor PolygonPatch/Polygon
        pos_lists = _find_all_by_local(search_root, "posList")
        if pos_lists and pos_lists[0].text:
            polygons.append(Polygon(_parse_pos_list(pos_lists[0].text)))

    if not polygons:
        return None
    if len(polygons) == 1:
        return polygons[0]
    return MultiPolygon(polygons)


def parse_catastro_xml(content: bytes) -> CatastroResult:
    """Interpreta una respuesta XML/GML del servicio WFS del Catastro.

    Clasifica la respuesta siguiendo las reglas del servicio INSPIRE del Catastro:
    - FeatureCollection con parcelas -> estado "ok"
    - ExceptionReport con "No records founded" -> estado "vacio"
    - Cualquier otro ExceptionReport o XML inválido/inesperado -> estado "fallida"
    """
    if not content or not content.strip():
        return CatastroResult(
            estado="fallida",
            motivo="El servicio del Catastro devolvió una respuesta vacía.",
            parcelas=[],
        )

    try:
        root = DefusedET.fromstring(content)
    except (stdlib_ET.ParseError, DefusedXmlException, ValueError):
        return CatastroResult(
            estado="fallida",
            motivo="La respuesta del Catastro no es un XML válido.",
            parcelas=[],
        )

    root_name = _local_name(root.tag)

    if root_name == "ExceptionReport":
        exc_texts = [
            (elem.text or "").strip()
            for elem in _find_all_by_local(root, "ExceptionText")
            if (elem.text or "").strip()
        ]
        full_message = " ".join(exc_texts) if exc_texts else "".join(root.itertext()).strip()
        if "no records founded" in full_message.lower():
            return CatastroResult(
                estado="vacio",
                motivo="No hay parcelas catastrales registradas en esta zona.",
                parcelas=[],
            )
        detail = full_message or "ExceptionReport sin detalle"
        return CatastroResult(
            estado="fallida",
            motivo=f"El servicio del Catastro devolvió un error: {detail}",
            parcelas=[],
        )

    if root_name != "FeatureCollection":
        return CatastroResult(
            estado="fallida",
            motivo=f"Respuesta XML inesperada del Catastro (elemento raíz <{root_name}>).",
            parcelas=[],
        )

    parcel_nodes = _find_all_by_local(root, "CadastralParcel")
    parcels: list[CatastroParcel] = []

    for node in parcel_nodes:
        refcat_elem = _find_first_by_local(node, "nationalCadastralReference")
        if refcat_elem is None or not (refcat_elem.text or "").strip():
            continue
        refcat = (refcat_elem.text or "").strip()

        area_elem = _find_first_by_local(node, "areaValue")
        area_catastro_m2: float | None = None
        if area_elem is not None and (area_elem.text or "").strip():
            try:
                area_catastro_m2 = float((area_elem.text or "").strip())
            except ValueError:
                area_catastro_m2 = None

        try:
            geom = _parse_parcel_geometry(node)
        except ValueError:
            geom = None

        if geom is None:
            continue

        parcels.append(
            CatastroParcel(
                refcat=refcat,
                area_catastro_m2=area_catastro_m2,
                geometry_4258=geom,
            )
        )

    if not parcels:
        return CatastroResult(
            estado="vacio",
            motivo="El Catastro devolvió una colección sin parcelas en esta zona.",
            parcelas=[],
        )

    return CatastroResult(estado="ok", motivo=None, parcelas=parcels)


class CatastroClient:
    """Cliente HTTP para el servicio WFS INSPIRE del Catastro."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = base_url or settings.catastro_wfs_url
        self.timeout = timeout if timeout is not None else settings.catastro_timeout_seconds
        self._http_client = http_client

    def _request(self, params: dict[str, str]) -> CatastroResult:
        try:
            if self._http_client is not None:
                response = self._http_client.get(self.base_url, params=params, timeout=self.timeout)
            else:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    response = client.get(self.base_url, params=params)
        except httpx.TimeoutException:
            return CatastroResult(
                estado="fallida",
                motivo=f"Tiempo de espera agotado ({self.timeout:.0f} s) al consultar el Catastro.",
                parcelas=[],
            )
        except httpx.RequestError as exc:
            return CatastroResult(
                estado="fallida",
                motivo=f"Error de conexión con el servicio del Catastro: {exc}",
                parcelas=[],
            )

        if response.status_code != 200:
            return CatastroResult(
                estado="fallida",
                motivo=f"El servicio del Catastro respondió con código HTTP {response.status_code}.",
                parcelas=[],
            )

        return parse_catastro_xml(response.content)

    def fetch_parcels_by_bbox(
        self,
        min_lon: float,
        min_lat: float,
        max_lon: float,
        max_lat: float,
    ) -> CatastroResult:
        """Consulta las parcelas catastrales dentro de un rectángulo en EPSG:4258.

        Con EPSG::4258 el WFS del Catastro exige orden LAT_MIN,LON_MIN,LAT_MAX,LON_MAX.
        """
        bbox_param = f"{min_lat:.8f},{min_lon:.8f},{max_lat:.8f},{max_lon:.8f}"
        params = {
            "service": "wfs",
            "version": "2",
            "request": "getfeature",
            "typenames": "cp:CadastralParcel",
            "srsname": "EPSG::4258",
            "bbox": bbox_param,
        }
        return self._request(params)

    def fetch_parcel_by_refcat(self, refcat: str) -> CatastroResult:
        """Consulta una parcela concreta por su referencia catastral."""
        params = {
            "service": "wfs",
            "version": "2",
            "request": "getfeature",
            "STOREDQUERIE_ID": "GetParcel",
            "srsname": "EPSG::4258",
            "refcat": refcat.strip(),
        }
        return self._request(params)
