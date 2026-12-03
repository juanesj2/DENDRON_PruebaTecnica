const ESTADO_INFO = {
  ok: {
    label: "OK",
    className: "status-ok",
  },
  vacio: {
    label: "Sin coincidencias",
    className: "status-warning",
  },
  fallida: {
    label: "Error de consulta",
    className: "status-error",
  },
  pendiente: {
    label: "Analizando...",
    className: "status-pending",
  },
};

const CAPA_LABELS = {
  catastro: "Catastro",
  red_natura_2000: "Red Natura 2000",
};

export default function FincaDetail({ finca, selectedRefcat, onSelectRefcat, isLoading }) {
  if (isLoading) {
    return (
      <section className="card">
        <p className="muted-text">Cargando análisis de la finca...</p>
      </section>
    );
  }

  if (!finca) {
    return (
      <section className="card empty-detail">
        <h2>Selecciona o crea una finca</h2>
        <p className="muted-text">
          Aquí verás la superficie calculada, el estado de las consultas al Catastro y Red Natura
          2000, y el desglose de cada parcela recortada sobre el mapa.
        </p>
      </section>
    );
  }

  const capaCatastro = (finca.capas || []).find((c) => c.capa === "catastro");
  const capaRedNatura = (finca.capas || []).find((c) => c.capa === "red_natura_2000");
  const espaciosRN = finca.red_natura_2000 || [];
  const sumaHa = (finca.parcelas || []).reduce((acc, p) => acc + p.ha_dentro, 0);
  const sumaPct = (finca.parcelas || []).reduce((acc, p) => acc + p.pct_finca, 0);
  const hayPendiente = (finca.capas || []).some((c) => c.estado === "pendiente");

  return (
    <section className="card detail-card">
      <div className="detail-header">
        <div>
          <h2>{finca.nombre}</h2>
          <p className="detail-subtitle">Sistema de origen: {finca.crs_origen}</p>
        </div>
        <div className="status-pills">
          {(finca.capas || []).map((capa) => {
            const meta = ESTADO_INFO[capa.estado] || ESTADO_INFO.ok;
            const nombreCapa = CAPA_LABELS[capa.capa] || capa.capa;
            return (
              <span key={capa.capa} className={`status-pill ${meta.className}`}>
                {nombreCapa}: {meta.label}
              </span>
            );
          })}
        </div>
      </div>

      <div className="metrics-grid">
        <div className="metric-box">
          <span className="metric-label">Superficie total</span>
          <strong className="metric-value">{finca.superficie_ha.toFixed(4)} ha</strong>
        </div>
        <div className="metric-box">
          <span className="metric-label">Parcelas afectadas</span>
          <strong className="metric-value">{finca.parcelas.length}</strong>
        </div>
        <div className="metric-box">
          <span className="metric-label">Suma parcelas</span>
          <strong className="metric-value">
            {finca.parcelas.length > 0 ? `${sumaHa.toFixed(4)} ha (${sumaPct.toFixed(1)} %)` : "—"}
          </strong>
        </div>
      </div>

      {hayPendiente && (
        <div className="alert alert-info" role="status">
          <strong>Análisis en curso en segundo plano</strong>
          <p>
            La finca ya está guardada con su superficie calculada. Estamos consultando el Catastro y
            Red Natura 2000; la pantalla se actualizará automáticamente al terminar.
          </p>
        </div>
      )}

      {capaCatastro?.estado === "fallida" && (
        <div className="alert alert-warning" role="status">
          <strong>La finca se ha guardado, pero no se pudo completar el cruce con el Catastro</strong>
          <p>
            Hemos calculado y guardado la superficie de la finca correctamente, pero el servicio
            externo del Catastro ha fallado en este momento.
          </p>
          {capaCatastro.motivo && <p className="alert-reason">Detalle: {capaCatastro.motivo}</p>}
        </div>
      )}

      {capaCatastro?.estado === "vacio" && (
        <div className="alert alert-info" role="status">
          <strong>No se han encontrado parcelas catastrales</strong>
          <p>{capaCatastro.motivo || "El Catastro no devuelve parcelas en la ubicación de esta finca."}</p>
        </div>
      )}

      {espaciosRN.length > 0 && (
        <div className="rn-section">
          <h3>Espacios protegidos · Red Natura 2000 (MITECO)</h3>
          <div className="rn-list">
            {espaciosRN.map((espacio) => (
              <div key={`${espacio.codigo}-${espacio.figura}`} className="rn-card">
                <div>
                  <strong className="rn-title">
                    {espacio.nombre} <span className="mono rn-code">{espacio.codigo}</span>
                  </strong>
                  <span className="rn-figura">{espacio.figura}</span>
                </div>
                <div className="rn-metrics">
                  <strong>{espacio.ha_dentro.toFixed(4)} ha</strong>
                  <span>{espacio.pct_finca.toFixed(2)} % de la finca</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {capaRedNatura?.estado === "fallida" && (
        <div className="alert alert-warning" role="status">
          <strong>No se pudo consultar Red Natura 2000 (MITECO)</strong>
          <p>{capaRedNatura.motivo}</p>
        </div>
      )}

      {finca.parcelas.length > 0 && (
        <div className="table-container">
          <div className="table-caption">
            Pulsa en una parcela para destacarla sobre el mapa.
          </div>
          <table className="parcels-table">
            <thead>
              <tr>
                <th>Referencia catastral</th>
                <th className="num">Hectáreas dentro</th>
                <th className="num">% de la finca</th>
                <th className="num">% de la parcela</th>
              </tr>
            </thead>
            <tbody>
              {finca.parcelas.map((parcela) => {
                const isSelected = parcela.refcat === selectedRefcat;
                return (
                  <tr
                    key={parcela.refcat}
                    className={isSelected ? "is-selected" : ""}
                    onClick={() =>
                      onSelectRefcat(isSelected ? null : parcela.refcat)
                    }
                  >
                    <td className="mono">{parcela.refcat}</td>
                    <td className="num">{parcela.ha_dentro.toFixed(4)} ha</td>
                    <td className="num">{parcela.pct_finca.toFixed(2)} %</td>
                    <td className="num">{parcela.pct_parcela.toFixed(2)} %</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
