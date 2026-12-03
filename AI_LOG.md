# Registro de uso de herramientas de IA (`AI_LOG.md`)

## Herramientas utilizadas y para qué

Durante la prueba se ha utilizado **Antigravity (modelo Gemini)** como asistente de desarrollo interactivo paso a paso, estructurando el trabajo en cinco fases con verificación y commit en cada hito:

- **Fase 1 (estructura y entorno):** definición de la estructura `backend/` + `frontend/`, `docker-compose.yml` para PostgreSQL 16, `.env.example` y configuración inicial de dependencias Python.
- **Fase 2 (cálculo geoespacial y Parte A):** implementación del módulo de validación CRS/WKT, cliente WFS del Catastro con parser GML, script `parte_a.py`, comprobaciones contra datos reales y redacción de `RESULTADOS.md`.
- **Fase 3 (API y tests):** creación de los modelos SQLAlchemy, endpoints FastAPI y batería de 42 tests con `pytest` y mocks HTTP (`respx`).
- **Fase 4 (frontend):** maquetación y componentes React (Vite) + mapa interactivo Leaflet con manejo de errores comprensibles para usuarios no técnicos.
- **Fase 5 (documentación):** revisión final de `README.md` y de este registro.

Todas las salidas numéricas, el comportamiento frente al Catastro real, los tests y la compilación del frontend se ejecutaron y comprobaron localmente antes de dar por válida cada fase.

---

## Casos reales en los que la IA se equivocó o se quedó corta

### 1. Descuadre de superficie al recortar en grados (`EPSG:4258`) y medir en geodésica

- **Qué ocurrió:** en la primera versión del motor de análisis (`backend/app/services/analysis.py`), la IA realizó la intersección (`finca.intersection(parcela)`) directamente sobre las geometrías en grados `EPSG:4258` y después calculó el área de cada recorte con `pyproj.Geod(ellps="GRS80")`.
- **Cómo me di cuenta:** al ejecutar `parte_a.py --verbose` contra las parcelas reales de «Los Pinarejos» y comprobar la pregunta 2 («¿Cuadra la suma con la pregunta 1?»), la suma de las 14 parcelas recortadas dio `136 088.80 m²` (`13.6089 ha`) frente a `136 088.05 m²` (`13.6088 ha`) de la finca: sobraban `+0.76 m²`. Al escribir un pequeño script de diagnóstico comprobando `unary_union`, solapes por pares y huecos sin cubrir, vimos que había `0.00 m²` de solape y `0.00 m²` sin cubrir, así que el error no venía del Catastro sino del propio algoritmo.
- **Causa real y corrección:** Shapely hace intersecciones en plano euclídeo `(lon, lat)`. Al partir un borde largo de `450 m` de la finca en varios vértices intermedios donde tocan las parcelas, esos vértices quedan sobre la línea recta en grados y no sobre la curva geodésica del elipsoide GRS80, alterando el área geodésica en `+0.76 m²`. Además, el cálculo geodésico se desviaba un `+0.035 %`–`+0.069 %` de `cp:areaValue` del Catastro (que calcula áreas en plano UTM). Se corrigió proyectando la finca y las parcelas al huso ETRS89/UTM dinámico correspondiente (`EPSG:25828`–`25831`) **antes** de recortar y medir: el descuadre bajó a `0.0000 m²` exactos (`135 999.5100 m²` = `13.6000 ha`) y las parcelas de Lugo y Tenerife pasaron a coincidir al `+0.020 %` y `+0.001 %` con el Catastro.

### 2. Uso de API deprecada de Shapely (`shapely.ops.transform`) y patrones anticuados detectados por el linter

- **Qué ocurrió:** en el código inicial de `geo.py`, la IA generó la reproyección de polígonos con `shapely.ops.transform(transformer.transform, geom)` (propio de versiones anteriores de Shapely). En `catastro.py` también usó un `except Exception:` genérico para parsear XML y en `main.py` escribió `db: Session = Depends(get_db)` en las firmas de los endpoints.
- **Cómo me di cuenta:** al ejecutar los scripts de diagnóstico con `shapely 2.2.0` apareció un `DeprecationWarning` avisando de que `shapely.ops.transform()` está obsoleta, y al pasar `ruff check backend` saltaron los avisos `BLE001` (captura de excepción demasiado amplia) y `B008` (llamada a `Depends` en valores por defecto).
- **Corrección:** se sustituyó por la función vectorizada `shapely.transform` operando sobre arrays NumPy (eliminando el warning), se acotó la captura XML a `(ElementTree.ParseError, DefusedXmlException, ValueError)` y se migró la inyección de sesión en FastAPI a `Annotated[Session, Depends(get_db)]`, dejando `ruff check backend` en 0 errores.

### 3. Formato de errores de validación en FastAPI (`{"detail": [...]}` en lugar de `{"detail": "mensaje"}`)

- **Qué ocurrió:** al diseñar la API en FastAPI, el comportamiento por defecto del framework ante un JSON mal formado o un campo con tipo incorrecto devuelve un HTTP `422` donde `detail` es una lista de diccionarios técnicos de Pydantic en inglés (`[{"type": "json_invalid", ...}]`). Eso se queda corto frente a dos requisitos del enunciado: devolver `{"detail": "mensaje"}` y mostrar errores comprensibles sin ser informático.
- **Cómo me di cuenta:** al revisar manualmente el contrato de la Parte B antes de escribir los tests de integración y plantear qué ocurriría si el evaluador automático enviaba un JSON roto o un `crs` con tipo inesperado.
- **Corrección:** se añadió un manejador personalizado `@app.exception_handler(RequestValidationError)` en `backend/app/main.py` que transforma esos errores en una cadena clara en español dentro de `{"detail": "..."}`, y se blindó el comportamiento con el test `test_post_finca_malformed_json_returns_readable_detail`.

### 4. Falso positivo asumido por la IA en Red Natura 2000 al mirar solo la respuesta por BBOX

- **Qué ocurrió:** al probar el servicio WFS del MITECO (`RN2000:rn2000`) con el rectángulo envolvente de «Los Pinarejos», el servidor devolvió 1 entidad (`ES4230014 — Serranía de Cuenca`). La IA dio por hecho en la primera versión del `README.md` que «Los Pinarejos» estaba cubierta al `100 %` por ese espacio sin comprobar la intersección real del polígono.
- **Cómo me di cuenta:** al ejecutar las pruebas reales de punta a punta en el navegador sobre la aplicación levantada, la interfaz mostró `Red Natura 2000: Sin coincidencias` en «Los Pinarejos» mientras que en una finca de prueba en Tenerife (`EPSG:4326`) sí detectó correctamente `Las Lagunetas` (`ES7020069`) y `Montes y cumbre de Tenerife` (`ES0000107`). Al inspeccionar la distancia real en UTM entre «Los Pinarejos» y el multipolígono de *Serranía de Cuenca*, confirmamos que la finca está en un enclave exterior a `425.32 m` del borde real del espacio protegido (solo caía dentro de su gran rectángulo envolvente).
- **Corrección:** el motor de recorte exacto estaba funcionando bien — lo que fallaba era la suposición redactada en la documentación. Se corrigió el `README.md` para reflejar el comportamiento real verificado y se añadió en la interfaz un acceso rápido de ejemplo en Tenerife (`EPSG:4326`) para probar en un clic tanto otro huso UTM (`25828`) como una intersección real con Red Natura 2000.
