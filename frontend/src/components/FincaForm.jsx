import { useState } from "react";

const CRS_OPTIONS = [
  { value: "EPSG:23030", label: "EPSG:23030 — ED50 / UTM huso 30 (planos antiguos)" },
  { value: "EPSG:25830", label: "EPSG:25830 — ETRS89 / UTM huso 30 (centro península)" },
  { value: "EPSG:25829", label: "EPSG:25829 — ETRS89 / UTM huso 29 (Galicia / oeste)" },
  { value: "EPSG:25828", label: "EPSG:25828 — ETRS89 / UTM huso 28 (Canarias)" },
  { value: "EPSG:25831", label: "EPSG:25831 — ETRS89 / UTM huso 31 (Cataluña / Baleares)" },
  { value: "EPSG:4258", label: "EPSG:4258 — ETRS89 en grados (longitud / latitud)" },
  { value: "EPSG:4326", label: "EPSG:4326 — WGS84 GPS (longitud / latitud)" },
  { value: "__custom__", label: "Otro código EPSG..." },
  { value: "", label: "Sin indicar (probar rechazo por falta de CRS)" },
];

const EJEMPLO_PINAREJOS = {
  nombre: "Los Pinarejos",
  crs: "EPSG:23030",
  geometria:
    "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, 578228.48 4456065.50, 578008.48 4456065.50, 578008.48 4456265.50, 577778.48 4456265.50, 577778.48 4455865.50))",
};

const EJEMPLO_TENERIFE = {
  nombre: "Monte Tenerife (Red Natura)",
  crs: "EPSG:4326",
  geometria:
    "POLYGON ((-16.398 28.444, -16.392 28.444, -16.392 28.448, -16.398 28.448, -16.398 28.444))",
};

const EJEMPLO_DUDOSA = {
  nombre: "Finca dudosa (prueba)",
  crs: "",
  geometria:
    "POLYGON ((578000 4456000, 578300 4456300, 578300 4456000, 578000 4456300, 578000 4456000))",
};

export default function FincaForm({ onSubmit, isSubmitting, errorMessage, onClearError }) {
  const [nombre, setNombre] = useState("");
  const [crsSelect, setCrsSelect] = useState("EPSG:23030");
  const [customCrs, setCustomCrs] = useState("");
  const [geometria, setGeometria] = useState("");
  const [background, setBackground] = useState(false);
  const [localError, setLocalError] = useState(null);

  const effectiveCrs = crsSelect === "__custom__" ? customCrs : crsSelect;

  function loadExample(example) {
    setNombre(example.nombre);
    setCrsSelect(example.crs);
    setCustomCrs("");
    setGeometria(example.geometria);
    setLocalError(null);
    onClearError?.();
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setLocalError(null);
    onClearError?.();

    if (!nombre.trim()) {
      setLocalError("Escribe un nombre para identificar la finca.");
      return;
    }
    if (!geometria.trim()) {
      setLocalError("Introduce el contorno de la finca en formato WKT (por ejemplo, POLYGON ((...))).");
      return;
    }

    const created = await onSubmit({
      nombre: nombre.trim(),
      geometria: geometria.trim(),
      crs: effectiveCrs.trim() ? effectiveCrs.trim() : null,
      background,
    });

    if (created) {
      setNombre("");
      setGeometria("");
    }
  }

  const visibleError = localError || errorMessage;

  return (
    <section className="card">
      <div className="card-header">
        <h2>Dar de alta una finca</h2>
        <div className="example-actions">
          <button
            type="button"
            className="btn-link"
            onClick={() => loadExample(EJEMPLO_PINAREJOS)}
            disabled={isSubmitting}
          >
            Los Pinarejos
          </button>
          <span className="sep">·</span>
          <button
            type="button"
            className="btn-link"
            onClick={() => loadExample(EJEMPLO_TENERIFE)}
            disabled={isSubmitting}
          >
            Tenerife (RN2000)
          </button>
          <span className="sep">·</span>
          <button
            type="button"
            className="btn-link btn-link-muted"
            onClick={() => loadExample(EJEMPLO_DUDOSA)}
            disabled={isSubmitting}
          >
            Finca inválida
          </button>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="finca-form" noValidate>
        <label className="field">
          <span>Nombre de la finca</span>
          <input
            type="text"
            value={nombre}
            onChange={(e) => setNombre(e.target.value)}
            placeholder="Ej. Los Pinarejos"
            disabled={isSubmitting}
          />
        </label>

        <label className="field">
          <span>Sistema de coordenadas (CRS)</span>
          <select
            value={crsSelect}
            onChange={(e) => setCrsSelect(e.target.value)}
            disabled={isSubmitting}
          >
            {CRS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        {crsSelect === "__custom__" && (
          <label className="field">
            <span>Código EPSG personalizado</span>
            <input
              type="text"
              value={customCrs}
              onChange={(e) => setCustomCrs(e.target.value)}
              placeholder="Ej. EPSG:23029"
              disabled={isSubmitting}
            />
          </label>
        )}

        <label className="field">
          <span>Límite de la finca (formato WKT)</span>
          <textarea
            rows={4}
            value={geometria}
            onChange={(e) => setGeometria(e.target.value)}
            placeholder="POLYGON ((x1 y1, x2 y2, x3 y3, x1 y1))"
            disabled={isSubmitting}
          />
        </label>

        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={background}
            onChange={(e) => setBackground(e.target.checked)}
            disabled={isSubmitting}
          />
          <span>Analizar en segundo plano (guardar al instante sin bloquear)</span>
        </label>

        {visibleError && (
          <div className="alert alert-error" role="alert">
            <strong>No se ha podido dar de alta la finca</strong>
            <p>{visibleError}</p>
          </div>
        )}

        <button type="submit" className="btn-primary" disabled={isSubmitting}>
          {isSubmitting ? "Analizando finca y consultando el Catastro..." : "Analizar y guardar finca"}
        </button>
      </form>
    </section>
  );
}
