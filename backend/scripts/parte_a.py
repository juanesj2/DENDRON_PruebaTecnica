"""Comando CLI de la Parte A: calcula las respuestas y genera resultados.json.

Uso desde la raíz del repositorio:
    python backend/scripts/parte_a.py
    python backend/scripts/parte_a.py --output resultados.json --verbose
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Permite ejecutar el script directamente desde la raíz del repositorio sin instalar el paquete
_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.services.analysis import analizar_finca
from app.services.catastro import CatastroClient
from app.services.geo import (
    GeoValidationError,
    calculate_geodesic_area_m2,
    calculate_utm_area_m2,
    validate_and_prepare_finca,
)

# Datos del enunciado (Parte A)
LOS_PINAREJOS_WKT = (
    "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, "
    "578228.48 4456065.50, 578008.48 4456065.50, "
    "578008.48 4456265.50, 577778.48 4456265.50, "
    "577778.48 4455865.50))"
)
LOS_PINAREJOS_CRS = "EPSG:23030"

OTRAS_PARCELAS_REFCATS = [
    "27023A14100219",  # Lugo (huso UTM 29 -> EPSG:25829)
    "38043A01700438",  # Tenerife (huso UTM 28 -> EPSG:25828)
]

FINCA_DUDOSA_WKT = (
    "POLYGON ((578000 4456000, 578300 4456300, "
    "578300 4456000, 578000 4456300, "
    "578000 4456000))"
)
FINCA_DUDOSA_CRS = None


def generar_resultados(
    catastro_client: CatastroClient | None = None,
    verbose: bool = False,
) -> dict:
    """Ejecuta todos los cálculos de la Parte A y devuelve el diccionario de resultados.json."""
    client = catastro_client or CatastroClient()

    # 1 y 2. Finca «Los Pinarejos» (superficie y cruce con parcelas catastrales)
    analisis = analizar_finca(
        LOS_PINAREJOS_WKT,
        LOS_PINAREJOS_CRS,
        catastro_client=client,
        include_red_natura=False,
    )
    capa_catastro = analisis.capas[0]
    if capa_catastro.estado != "ok":
        raise RuntimeError(
            f"No se pudieron obtener las parcelas de Los Pinarejos "
            f"(estado={capa_catastro.estado}, motivo={capa_catastro.motivo})."
        )

    parcelas_json = [
        {
            "refcat": p.refcat,
            "ha_dentro": p.ha_dentro,
            "pct_finca": p.pct_finca,
            "pct_parcela": p.pct_parcela,
        }
        for p in analisis.parcelas
    ]

    if verbose:
        geod_m2 = calculate_geodesic_area_m2(analisis.geometry_4258)
        suma_m2 = sum(p.area_dentro_m2 for p in analisis.parcelas)
        suma_ha_round = sum(p.ha_dentro for p in analisis.parcelas)
        suma_pct = sum(p.pct_finca for p in analisis.parcelas)
        print(
            f"[Los Pinarejos] UTM EPSG:{analisis.utm_epsg}: "
            f"{analisis.superficie_m2:.2f} m² ({analisis.superficie_ha:.4f} ha)"
        )
        print(f"[Los Pinarejos] Comprobación geodésica GRS80: {geod_m2:.2f} m² ({geod_m2 / 10_000:.4f} ha)")
        print(
            f"[Los Pinarejos] Parcelas recortadas ({len(analisis.parcelas)}): "
            f"suma exacta={suma_m2:.4f} m² ({suma_m2 / 10_000:.4f} ha) | "
            f"suma redondeada={suma_ha_round:.4f} ha | suma pct={suma_pct:.2f}%"
        )
        for p in analisis.parcelas:
            print(
                f"  - {p.refcat}: {p.ha_dentro:.4f} ha | {p.pct_finca:.2f}% finca | "
                f"{p.pct_parcela:.2f}% parcela (utm_parcela={p.area_parcela_m2:.2f} m², "
                f"catastro={p.area_catastro_m2} m²)"
            )

    # 3. Otras dos parcelas por referencia catastral (Lugo y Tenerife)
    otras_parcelas_json: dict[str, dict[str, float]] = {}
    for refcat in OTRAS_PARCELAS_REFCATS:
        res = client.fetch_parcel_by_refcat(refcat)
        if res.estado != "ok" or not res.parcelas:
            raise RuntimeError(
                f"No se pudo consultar la parcela {refcat} "
                f"(estado={res.estado}, motivo={res.motivo})."
            )
        parcel = res.parcelas[0]
        utm_m2, utm_epsg = calculate_utm_area_m2(parcel.geometry_4258)
        catastro_m2 = parcel.area_catastro_m2 if parcel.area_catastro_m2 is not None else 0.0

        otras_parcelas_json[refcat] = {
            "superficie_calculada_m2": round(utm_m2, 2),
            "superficie_catastro_m2": round(catastro_m2, 2),
        }

        if verbose:
            geod_m2 = calculate_geodesic_area_m2(parcel.geometry_4258)
            diff_utm = utm_m2 - catastro_m2
            diff_geod = geod_m2 - catastro_m2
            pct_utm = (diff_utm / catastro_m2 * 100.0) if catastro_m2 else 0.0
            pct_geod = (diff_geod / catastro_m2 * 100.0) if catastro_m2 else 0.0
            print(
                f"[{refcat}] Catastro={catastro_m2:.2f} m² | "
                f"UTM EPSG:{utm_epsg}={utm_m2:.2f} m² (diff={diff_utm:+.2f} m², {pct_utm:+.4f}%) | "
                f"Geodésica={geod_m2:.2f} m² (diff={diff_geod:+.2f} m², {pct_geod:+.4f}%)"
            )

    # 4. Finca dudosa (sin CRS y con auto-intersección)
    try:
        validated_dudosa = validate_and_prepare_finca(FINCA_DUDOSA_WKT, FINCA_DUDOSA_CRS)
        finca_dudosa_json = {
            "aceptada": True,
            "superficie_ha": round(validated_dudosa.area_ha, 4),
            "motivo": None,
        }
    except GeoValidationError as exc:
        finca_dudosa_json = {
            "aceptada": False,
            "superficie_ha": None,
            "motivo": str(exc),
        }

    if verbose:
        print(f"[Finca dudosa] aceptada={finca_dudosa_json['aceptada']} | motivo={finca_dudosa_json['motivo']}")

    return {
        "superficie_ha": analisis.superficie_ha,
        "parcelas": parcelas_json,
        "otras_parcelas": otras_parcelas_json,
        "finca_dudosa": finca_dudosa_json,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ejecuta los cálculos de la Parte A y guarda resultados.json."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "resultados.json",
        help="Ruta de salida para resultados.json (por defecto, la raíz del repositorio).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Muestra diagnósticos detallados y comprobaciones cruzadas por consola.",
    )
    args = parser.parse_args()

    resultados = generar_resultados(verbose=args.verbose)
    args.output.write_text(
        json.dumps(resultados, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Resultados guardados correctamente en: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
