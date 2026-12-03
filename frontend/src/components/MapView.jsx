import { useEffect, useRef } from "react";
import L from "leaflet";

const SPAIN_CENTER = [40.25, -3.7];
const SPAIN_ZOOM = 6;

const PARCEL_COLORS = [
  "#0f766e",
  "#2563eb",
  "#d97706",
  "#7c3aed",
  "#db2777",
  "#059669",
  "#ea580c",
  "#4f46e5",
];

function getParcelColor(index) {
  return PARCEL_COLORS[index % PARCEL_COLORS.length];
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export default function MapView({ finca, selectedRefcat, onSelectRefcat }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const fincaLayerRef = useRef(null);
  const parcelsLayerRef = useRef(null);
  const redNaturaLayerRef = useRef(null);
  const parcelLayersByRefcat = useRef(new Map());

  // Inicializa el mapa Leaflet una sola vez
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: SPAIN_CENTER,
      zoom: SPAIN_ZOOM,
      zoomControl: true,
    });

    const osmLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
    });

    const satelliteLayer = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      {
        attribution: "Tiles &copy; Esri — Imágenes satélite",
        maxZoom: 19,
      }
    );

    const redNaturaGroup = L.featureGroup();
    const parcelsGroup = L.featureGroup().addTo(map);
    const fincaGroup = L.featureGroup().addTo(map);

    satelliteLayer.addTo(map);
    redNaturaGroup.addTo(map);

    L.control
      .layers(
        {
          "Vista satélite": satelliteLayer,
          "Mapa callejero (OSM)": osmLayer,
        },
        {
          "Parcelas catastrales": parcelsGroup,
          "Red Natura 2000 (MITECO)": redNaturaGroup,
        },
        { position: "topright" }
      )
      .addTo(map);

    fincaLayerRef.current = fincaGroup;
    parcelsLayerRef.current = parcelsGroup;
    redNaturaLayerRef.current = redNaturaGroup;
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
      fincaLayerRef.current = null;
      parcelsLayerRef.current = null;
      redNaturaLayerRef.current = null;
    };
  }, []);

  // Dibuja la finca, las parcelas recortadas y los espacios Red Natura 2000
  useEffect(() => {
    const map = mapRef.current;
    const fincaGroup = fincaLayerRef.current;
    const parcelsGroup = parcelsLayerRef.current;
    const redNaturaGroup = redNaturaLayerRef.current;
    if (!map || !fincaGroup || !parcelsGroup || !redNaturaGroup) return;

    fincaGroup.clearLayers();
    parcelsGroup.clearLayers();
    redNaturaGroup.clearLayers();
    parcelLayersByRefcat.current.clear();

    if (!finca || !finca.geometria_geojson) {
      map.setView(SPAIN_CENTER, SPAIN_ZOOM);
      return;
    }

    // 1. Espacios Red Natura 2000 recortados
    (finca.red_natura_2000 || []).forEach((espacio) => {
      if (!espacio.geometria_geojson) return;
      const rnLayer = L.geoJSON(espacio.geometria_geojson, {
        style: {
          color: "#06b6d4",
          weight: 2.2,
          dashArray: "3 5",
          fillColor: "#06b6d4",
          fillOpacity: 0.14,
        },
      });
      rnLayer.bindPopup(
        `<div class="map-popup">
          <strong>Red Natura 2000 · ${escapeHtml(espacio.codigo)}</strong>
          <div>${escapeHtml(espacio.nombre)} (${escapeHtml(espacio.figura)})</div>
          <div>Superficie afectada: <b>${espacio.ha_dentro.toFixed(4)} ha (${espacio.pct_finca.toFixed(2)} %)</b></div>
        </div>`
      );
      rnLayer.addTo(redNaturaGroup);
    });

    // 2. Parcelas recortadas
    (finca.parcelas || []).forEach((parcela, index) => {
      if (!parcela.geometria_geojson) return;
      const color = getParcelColor(index);
      const layer = L.geoJSON(parcela.geometria_geojson, {
        style: {
          color,
          weight: 1.5,
          fillColor: color,
          fillOpacity: 0.34,
        },
      });

      layer.bindPopup(
        `<div class="map-popup">
          <strong>Parcela ${escapeHtml(parcela.refcat)}</strong>
          <div>Dentro de la finca: <b>${parcela.ha_dentro.toFixed(4)} ha</b></div>
          <div>Ocupa el <b>${parcela.pct_finca.toFixed(2)} %</b> de la finca</div>
          <div>Entra el <b>${parcela.pct_parcela.toFixed(2)} %</b> de la parcela</div>
        </div>`
      );

      layer.on("click", () => {
        onSelectRefcat?.(parcela.refcat);
      });

      layer.addTo(parcelsGroup);
      parcelLayersByRefcat.current.set(parcela.refcat, { layer, baseColor: color });
    });

    // 3. Contorno de la finca (verde brillante para destacar bien sobre vista satélite)
    const fincaOutline = L.geoJSON(finca.geometria_geojson, {
      interactive: false,
      style: {
        color: "#4ade80",
        weight: 3.2,
        dashArray: "6 4",
        fillColor: "#16a34a",
        fillOpacity: finca.parcelas?.length ? 0.04 : 0.22,
      },
    });
    fincaOutline.addTo(fincaGroup);

    const bounds = fincaGroup.getBounds();
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 17 });
    }
  }, [finca, onSelectRefcat]);

  // Resalta la parcela seleccionada desde la tabla o el mapa
  useEffect(() => {
    parcelLayersByRefcat.current.forEach(({ layer, baseColor }, refcat) => {
      const isSelected = refcat === selectedRefcat;
      layer.setStyle({
        color: isSelected ? "#ffffff" : baseColor,
        weight: isSelected ? 3 : 1.5,
        fillColor: baseColor,
        fillOpacity: isSelected ? 0.62 : 0.34,
      });
      if (isSelected) {
        layer.bringToFront();
      }
    });
  }, [selectedRefcat]);

  return (
    <div className="map-wrapper">
      <div ref={containerRef} className="map-canvas" />
      <div className="map-legend">
        <span className="legend-item">
          <span className="legend-swatch legend-finca" />
          Límite de la finca
        </span>
        <span className="legend-item">
          <span className="legend-swatch legend-parcel" />
          Parcelas catastrales
        </span>
        <span className="legend-item">
          <span className="legend-swatch legend-rn" />
          Red Natura 2000
        </span>
      </div>
    </div>
  );
}
