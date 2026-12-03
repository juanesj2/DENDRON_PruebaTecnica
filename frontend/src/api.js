/**
 * Cliente HTTP para comunicarse con la API de Dendron (FastAPI).
 * Traduce errores de red o del servidor a mensajes claros para usuarios no técnicos.
 */

const API_BASE_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function parseResponse(response) {
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    if (data && typeof data.detail === "string" && data.detail.trim()) {
      throw new ApiError(data.detail, response.status);
    }
    if (response.status === 404) {
      throw new ApiError("No se ha encontrado la finca solicitada.", 404);
    }
    if (response.status >= 500) {
      throw new ApiError(
        "El servidor ha tenido un problema inesperado al procesar la solicitud. Inténtalo de nuevo en unos instantes.",
        response.status
      );
    }
    throw new ApiError(
      "Los datos introducidos no son válidos. Revisa el formulario e inténtalo de nuevo.",
      response.status
    );
  }

  return data;
}

async function request(path, options = {}) {
  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    });
    return await parseResponse(response);
  } catch (err) {
    if (err instanceof ApiError) {
      throw err;
    }
    throw new ApiError(
      "No se pudo conectar con el servidor. Comprueba que la API está en marcha y vuelve a intentarlo."
    );
  }
}

export function listarFincas() {
  return request("/fincas");
}

export function obtenerFinca(id) {
  return request(`/fincas/${id}`);
}

export function crearFinca({ nombre, geometria, crs, background = false }) {
  const query = background ? "?background=true" : "";
  return request(`/fincas${query}`, {
    method: "POST",
    body: JSON.stringify({
      nombre,
      geometria,
      crs: crs && crs.trim() ? crs.trim() : null,
    }),
  });
}

export function eliminarFinca(id) {
  return request(`/fincas/${id}`, {
    method: "DELETE",
  });
}
