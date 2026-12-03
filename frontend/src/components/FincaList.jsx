export default function FincaList({ fincas, selectedId, onSelect, isLoading, errorMessage }) {
  return (
    <section className="card">
      <div className="card-header">
        <h2>Fincas guardadas</h2>
        <span className="badge-count">{fincas.length}</span>
      </div>

      {errorMessage && (
        <div className="alert alert-error" role="alert">
          <p>{errorMessage}</p>
        </div>
      )}

      {isLoading ? (
        <p className="muted-text">Cargando fincas...</p>
      ) : fincas.length === 0 ? (
        <p className="muted-text">
          Todavía no hay ninguna finca registrada. Usa el formulario superior para analizar la primera.
        </p>
      ) : (
        <ul className="finca-list">
          {fincas.map((finca) => {
            const isSelected = finca.id === selectedId;
            return (
              <li key={finca.id}>
                <button
                  type="button"
                  className={`finca-list-item ${isSelected ? "is-selected" : ""}`}
                  onClick={() => onSelect(finca.id)}
                >
                  <span className="finca-item-name">{finca.nombre}</span>
                  <span className="finca-item-area">{finca.superficie_ha.toFixed(4)} ha</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
