# Resultados de la Parte A

Este documento recoge las respuestas a la Parte A de la prueba técnica, cómo se obtuvieron con el script [backend/scripts/parte_a.py](backend/scripts/parte_a.py), las decisiones técnicas tomadas y las comprobaciones realizadas sobre los datos reales del servicio WFS INSPIRE del Catastro.

## Cómo reproducir los resultados

Desde la raíz del repositorio (con el entorno virtual `.venv` activado):

```bash
python backend/scripts/parte_a.py --verbose
```

El comando consulta el servicio público del Catastro (configurable mediante `CATASTRO_WFS_URL`), ejecuta los cálculos usando el mismo motor geoespacial que luego utiliza la API ([backend/app/services/geo.py](backend/app/services/geo.py), [backend/app/services/catastro.py](backend/app/services/catastro.py) y [backend/app/services/analysis.py](backend/app/services/analysis.py)) y guarda la salida en [resultados.json](resultados.json).

---

## 1. Superficie de «Los Pinarejos»

- **Superficie calculada:** **`13.6000 ha`** (`135 999.51 m²` en `EPSG:25830`).

### Cómo se obtuvo y por qué se eligió este método

1. **Validación y reproyección del datum (`EPSG:23030 → EPSG:4258 → EPSG:25830`):**
   La finca llega en `EPSG:23030` (ED50 / UTM huso 30). Se transforma primero a `EPSG:4258` (ETRS89 geográfico) mediante `pyproj.Transformer(..., always_xy=True)` para poder consultar el Catastro en su sistema oficial. Si se tratasen esas coordenadas directamente como ETRS89 sin transformar el datum, el centroide de la finca quedaría desplazado **`235.57 m`**, cayendo sobre otras parcelas.
2. **Cálculo de superficie en el huso ETRS89 / UTM correspondiente:**
   Para calcular áreas reales en metros (nunca en grados), el motor determina dinámicamente el huso UTM del centroide de la finca (`EPSG:25828` a `EPSG:25831` en España). En Villalba de la Sierra (longitud `-2.084°`), corresponde `EPSG:25830` (huso 30).
   Se eligió **ETRS89 / UTM dinámico** como método principal frente a la superficie geodésica directa por dos motivos:
   - Es coherente con el sistema métrico en el que el Catastro calcula su `cp:areaValue`, lo que reduce las discrepancias por factor de escala al mínimo.
   - Permite realizar los recortes (intersecciones) en un plano métrico donde los segmentos rectos de la finca siguen siendo rectos, garantizando aditividad exacta entre la finca y la suma de sus parcelas recortadas (`0.0000 m²` de diferencia).

### Comprobaciones realizadas

- **Comprobación geométrica directa sobre el polígono original:** la finca tiene forma de «L» formada por dos rectángulos de `450 m × 200 m` (`90 000 m²`) y `230 m × 200 m` (`46 000 m²`), que suman exactamente `136 000.00 m²` (`13.6000 ha`) en ED50/UTM 30. Al pasar al datum ETRS89 (`EPSG:25830`), el área es `135 999.51 m²` (una variación mínima de `-0.49 m²`, coherente con el cambio de elipsoide Hayford → GRS80).
- **Comprobación cruzada con superficie geodésica (elipsoide GRS80):** usando `pyproj.Geod(ellps="GRS80")`, la superficie es `136 088.05 m²` (`13.6088 ha`). La diferencia del `+0.065 %` se explica por el factor de escala de la proyección UTM en Cuenca (a unos `78 km` al este del meridiano central del huso 30, $k \approx 0.999675$, por lo que $k^2 \approx 0.99935$).

---

## 2. Parcelas catastrales que ocupa «Los Pinarejos»

Al consultar el WFS del Catastro por el rectángulo envolvente (`bbox=40.247721,-2.086795,40.251366,-2.081480`, respetando el orden `LAT,LON` que exige `EPSG::4258`), el servicio devuelve **19 parcelas**.

Al invertir las coordenadas de `gml:posList` de `(lat, lon)` a `(lon, lat)`, proyectarlas a `EPSG:25830` y recortar cada parcela contra el polígono exacto en forma de «L», **5 parcelas quedan fuera** (caían en la esquina vacía del rectángulo envolvente) y **14 parcelas intersecan realmente con la finca**:

| Referencia catastral | Superficie dentro (ha) | % de la finca | % de la parcela |
| --- | ---: | ---: | ---: |
| `16255A50900041` | 2.7674 | 20.35 % | 56.31 % |
| `16255A50900027` | 1.9430 | 14.29 % | 39.66 % |
| `16255A50909011` | 1.6939 | 12.46 % | 17.36 % |
| `16255A50900048` | 1.4594 | 10.73 % | 99.67 % |
| `16255A50900049` | 1.3256 | 9.75 % | 92.10 % |
| `16255A50900043` | 1.3144 | 9.67 % | 100.00 % |
| `16255A50900026` | 1.0908 | 8.02 % | 52.06 % |
| `16255A50900042` | 0.6885 | 5.06 % | 100.00 % |
| `16255A50900050` | 0.5918 | 4.35 % | 36.17 % |
| `16255A50900025` | 0.3671 | 2.70 % | 13.51 % |
| `16255A50909015` | 0.3021 | 2.22 % | 11.33 % |
| `16255A50900051` | 0.0208 | 0.15 % | 1.02 % |
| `16255A51000079` | 0.0187 | 0.14 % | 1.81 % |
| `16255A51000080` | 0.0164 | 0.12 % | 0.79 % |
| **Total (valores redondeados)** | **13.5999** | **100.01 %** | — |
| **Total exacto sin redondeo** | **13.6000** (`135 999.51 m²`) | **100.00 %** | — |

### ¿Cuadra la suma con la pregunta 1?

**Sí, cuadra exactamente.**

- **Sin redondeo intermedio:** la suma de las 14 intersecciones es `135 999.5100 m²` (`13.6000 ha`), idéntica a la superficie de la finca (`135 999.5100 m²`), con `0.0000 m²` de huecos sin cubrir y `0.0000 m²` de solape entre parcelas catastrales.
- **Con los valores redondeados del JSON:** al sumar 14 números redondeados a 4 decimales en hectáreas sale `13.5999 ha` (`-0.0001 ha`, equivalente a `1 m²`), y al sumar 14 porcentajes redondeados a 2 decimales sale `100.01 %` (`+0.01 %`). Ambas diferencias son únicamente el efecto esperado del redondeo individual por fila.
- **Cálculo de `pct_parcela`:** el denominador utilizado es la superficie geométrica completa de la parcela calculada con el mismo método (`EPSG:25830`) y no `cp:areaValue`, para que las parcelas completamente contenidas dentro de la finca (`16255A50900043` y `16255A50900042`) den exactamente `100.00 %` y nunca superen el `100 %` por pequeñas discrepancias entre geometría y área alfanumérica.

---

## 3. Comparación de las parcelas de Lugo y Tenerife

Se consultaron ambas referencias catastrales mediante `STOREDQUERIE_ID=GetParcel&srsname=EPSG::4258` y se comprobó que ninguna tiene huecos interiores ni múltiples polígonos en su GML. Al calcular el área en su huso ETRS89 / UTM correspondiente y compararla con `cp:areaValue` y con la comprobación geodésica:

| Referencia | Ubicación | Huso correcto | `cp:areaValue` (Catastro) | Calculada UTM (huso correcto) | Diferencia UTM vs Catastro | Comprobación Geodésica (GRS80) | Si se forzara mal `EPSG:25830` |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `27023A14100219` | Lugo | `EPSG:25829` (29) | `18 409.00 m²` | **`18 412.72 m²`** | `+3.72 m²` (`+0.020 %`) | `18 421.70 m²` (`+0.069 %`) | `18 471.43 m²` (`+0.339 %`) |
| `38043A01700438` | Tenerife | `EPSG:25828` (28) | `1 944 084.00 m²` | **`1 944 105.31 m²`** | `+21.31 m²` (`+0.001 %`) | `1 944 766.11 m²` (`+0.035 %`) | `2 027 764.65 m²` (`+4.304 %`) |

### Por qué existe diferencia entre la superficie calculada y `cp:areaValue`

1. **Diferencia residual mínima con el huso correcto (`+3.72 m²` en Lugo y `+21.31 m²` en Tenerife, menos del `0.02 %`):**
   - El servicio WFS INSPIRE sirve los vértices en grados decimales (`EPSG:4258`) con precisión finita, por lo que al reproyectar de vuelta a UTM se introduce un pequeño redondeo geométrico.
   - `cp:areaValue` se publica redondeado a metros cuadrados enteros y procede del mantenimiento alfanumérico/cartográfico interno del Catastro (en Canarias sobre REGCAN95 / UTM 28N, prácticamente idéntico a ETRS89 / UTM 28N).
2. **Diferencia respecto al cálculo geodésico sobre el elipsoide GRS80 (`+12.70 m²` en Lugo y `+682.11 m²` en Tenerife):**
   - La proyección UTM aplica un factor de escala $k$ (igual a `0.9996` en el meridiano central del huso) que reduce ligeramente las áreas planas proyectadas respecto a la superficie real sobre el elipsoide. Como el Catastro calcula `cp:areaValue` en plano UTM, el valor en `EPSG:25829` / `EPSG:25828` se acerca todavía más al oficial que el geodésico.
3. **Importancia de elegir dinámicamente el huso UTM:**
   - Como muestra la última columna de la tabla, si el código hubiera fijado `EPSG:25830` para toda España, en Tenerife (huso 28) el error de distorsión de proyección ascendería a **`+83 680.65 m²`** (**`+8.37 ha`**, un **`+4.30 %`** de error). Elegir el huso dinámicamente según el centroide (o usar cálculo geodésico) evita por completo este fallo.

---

## 4. Evaluación de la finca dudosa

Polígono recibido por correo sin CRS:

```text
POLYGON ((578000 4456000, 578300 4456300, 578300 4456000, 578000 4456300, 578000 4456000))
```

- **Decisión:** **Rechazada** (`aceptada: false`, `superficie_ha: null`).
- **Motivos (falla por dos razones independientes):**
  1. **No indica el sistema de coordenadas (`crs: null`):** aunque la magnitud de los números recuerda a coordenadas UTM en metros, no se puede adivinar si son ED50 (`EPSG:23030`) o ETRS89 (`EPSG:25830`) ni el huso; asumir uno podría desplazar la finca cientos de metros.
  2. **Geometría topológicamente inválida (auto-intersección):** el orden de los vértices dibuja una figura en «X» o pajarita (*bowtie*) cuyo contorno se cruza consigo mismo en `(578150, 4456150)` (`Self-intersection[578150 4456150]`). No se repara automáticamente (`make_valid` / `buffer(0)`), porque cualquier reparación automática dividiría o reinterpretaría los triángulos cambiando la superficie real sin conocimiento del propietario. Hay que devolver el error al usuario para que corrija el contorno y confirme el CRS.
