import { useCallback, useEffect, useState } from "react";
import { crearFinca, eliminarFinca, listarFincas, obtenerFinca } from "./api";
import FincaDetail from "./components/FincaDetail";
import FincaForm from "./components/FincaForm";
import FincaList from "./components/FincaList";
import MapView from "./components/MapView";

export default function App() {
  const [fincas, setFincas] = useState([]);
  const [selectedFinca, setSelectedFinca] = useState(null);
  const [selectedRefcat, setSelectedRefcat] = useState(null);

  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [deletingId, setDeletingId] = useState(null);

  const [listError, setListError] = useState(null);
  const [formError, setFormError] = useState(null);
  const [detailError, setDetailError] = useState(null);

  const loadDetail = useCallback(async (id) => {
    setIsLoadingDetail(true);
    setDetailError(null);
    setSelectedRefcat(null);
    try {
      const detail = await obtenerFinca(id);
      setSelectedFinca(detail);
    } catch (err) {
      setDetailError(err.message);
    } finally {
      setIsLoadingDetail(false);
    }
  }, []);

  const loadList = useCallback(
    async (selectFirstIfEmpty = false) => {
      setIsLoadingList(true);
      setListError(null);
      try {
        const items = await listarFincas();
        setFincas(items);
        if (selectFirstIfEmpty && items.length > 0) {
          await loadDetail(items[0].id);
        }
      } catch (err) {
        setListError(err.message);
      } finally {
        setIsLoadingList(false);
      }
    },
    [loadDetail]
  );

  useEffect(() => {
    loadList(true);
  }, [loadList]);

  // Si alguna capa está analizándose en segundo plano, refresca automáticamente hasta completar
  const hasPendingLayer = (selectedFinca?.capas || []).some((c) => c.estado === "pendiente");
  const selectedFincaId = selectedFinca?.id ?? null;

  useEffect(() => {
    if (!hasPendingLayer || !selectedFincaId) return undefined;

    const timer = setInterval(async () => {
      try {
        const updated = await obtenerFinca(selectedFincaId);
        setSelectedFinca(updated);
      } catch {
        // Silencioso durante el polling; si falla permanentemente el usuario puede recargar
      }
    }, 1200);

    return () => clearInterval(timer);
  }, [hasPendingLayer, selectedFincaId]);

  async function handleCreateFinca(payload) {
    setIsSubmitting(true);
    setFormError(null);
    setDetailError(null);
    try {
      const created = await crearFinca(payload);
      setSelectedFinca(created);
      setSelectedRefcat(null);
      setFincas((prev) => [
        {
          id: created.id,
          nombre: created.nombre,
          superficie_ha: created.superficie_ha,
        },
        ...prev.filter((item) => item.id !== created.id),
      ]);
      return created;
    } catch (err) {
      setFormError(err.message);
      return null;
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleDeleteFinca(finca) {
    setDeletingId(finca.id);
    setListError(null);
    try {
      await eliminarFinca(finca.id);
      const remaining = fincas.filter((item) => item.id !== finca.id);
      setFincas(remaining);

      if (selectedFinca?.id === finca.id) {
        setSelectedRefcat(null);
        if (remaining.length > 0) {
          await loadDetail(remaining[0].id);
        } else {
          setSelectedFinca(null);
        }
      }
    } catch (err) {
      setListError(err.message);
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-brand">
          <span className="brand-dot" aria-hidden="true" />
          <div>
            <h1>Dendron</h1>
            <p>Plataforma de gestión forestal y cruce catastral</p>
          </div>
        </div>
      </header>

      <main className="workspace">
        <aside className="sidebar">
          <FincaForm
            onSubmit={handleCreateFinca}
            isSubmitting={isSubmitting}
            errorMessage={formError}
            onClearError={() => setFormError(null)}
          />
          <FincaList
            fincas={fincas}
            selectedId={selectedFinca?.id ?? null}
            deletingId={deletingId}
            onSelect={loadDetail}
            onDelete={handleDeleteFinca}
            isLoading={isLoadingList}
            errorMessage={listError}
          />
        </aside>

        <div className="main-panel">
          <MapView
            finca={selectedFinca}
            selectedRefcat={selectedRefcat}
            onSelectRefcat={setSelectedRefcat}
          />

          {detailError && (
            <div className="alert alert-error" role="alert">
              <p>{detailError}</p>
            </div>
          )}

          <FincaDetail
            finca={selectedFinca}
            selectedRefcat={selectedRefcat}
            onSelectRefcat={setSelectedRefcat}
            isLoading={isLoadingDetail}
          />
        </div>
      </main>
    </div>
  );
}
