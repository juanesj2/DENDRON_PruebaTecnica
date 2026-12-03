export default function FincaList({
  fincas,
  selectedId,
  deletingId,
  onSelect,
  onDelete,
  isLoading,
  errorMessage,
}) {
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
            const isDeleting = finca.id === deletingId;
            return (
              <li key={finca.id} className={`finca-list-row ${isSelected ? "is-selected" : ""}`}>
                <button
                  type="button"
                  className="finca-list-item"
                  onClick={() => onSelect(finca.id)}
                  disabled={isDeleting}
                >
                  <span className="finca-item-name">
                    {finca.nombre}
                    <span className="finca-item-id">#{finca.id}</span>
                  </span>
                  <span className="finca-item-area">{finca.superficie_ha.toFixed(4)} ha</span>
                </button>
                <button
                  type="button"
                  className="btn-delete"
                  title={`Eliminar ${finca.nombre} (#${finca.id})`}
                  aria-label={`Eliminar ${finca.nombre}`}
                  onClick={() => onDelete(finca)}
                  disabled={isDeleting}
                >
                  {isDeleting ? "…" : "×"}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
