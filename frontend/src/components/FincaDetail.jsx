const ESTADO_INFO = {
  ok: {
    label: "Catastro consultado correctamente",
    className: "status-ok",
  },
  vacio: {
    label: "Sin parcelas en esta zona",
    className: "status-warning",
  },
  fallida: {
    label: "Error al consultar el Catastro",
    className: "status-error",
  },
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
          Aquí verás la superficie calculada, el estado de la consulta al Catastro y el desglose
          de cada parcela recortada sobre el mapa.
        </p>
      </section>
    );
  }

  const capaCatastro = (finca.capas || []).find((c) => c.capa === "catastro");
  const estadoMeta = ESTADO_INFO[capaCatastro?.estado] || ESTADO_INFO.ok;
  const sumaHa = (finca.parcelas || []).reduce((acc, p) => acc + p.ha_dentro, 0);
  const sumaPct = (finca.parcelas || []).reduce((acc, p) => acc + p.pct_finca, 0);

  return (
    <section className="card detail-card">
      <div className="detail-header">
        <div>
          <h2>{finca.nombre}</h2>
          <p className="detail-subtitle">Sistema de origen: {finca.crs_origen}</p>
        </div>
        {capaCatastro && (
          <span className={`status-pill ${estadoMeta.className}`}>{estadoMeta.label}</span>
        )}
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
