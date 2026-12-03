"""Aplicación FastAPI para la gestión y análisis catastral/ambiental de fincas forestales."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.config import get_settings
from app.database import get_db, init_db
from app.models import Finca, FincaCapa, FincaParcela, FincaRedNatura
from app.schemas import FincaCreateRequest, FincaDetailOut, FincaListItem
from app.services.analysis import FincaAnalisis, analizar_finca_validada
from app.services.geo import (
    GeoValidationError,
    ValidatedGeometry,
    geometry_to_geojson,
    validate_and_prepare_finca,
)

DbSession = Annotated[Session, Depends(get_db)]


def _aplicar_resultado_analisis(finca: Finca, analisis: FincaAnalisis) -> None:
    """Reemplaza parcelas, espacios Red Natura 2000 y estados de capas en una finca ORM."""
    finca.parcelas = [
        FincaParcela(
            refcat=p.refcat,
            ha_dentro=p.ha_dentro,
            pct_finca=p.pct_finca,
            pct_parcela=p.pct_parcela,
            geometria_geojson=geometry_to_geojson(p.geometry_recortada_4258),
        )
        for p in analisis.parcelas
    ]
    finca.red_natura_2000 = [
        FincaRedNatura(
            codigo=rn.codigo,
            nombre=rn.nombre,
            figura=rn.figura,
            ha_dentro=rn.ha_dentro,
            pct_finca=rn.pct_finca,
            geometria_geojson=geometry_to_geojson(rn.geometry_recortada_4258),
        )
        for rn in analisis.red_natura_2000
    ]
    finca.capas = [
        FincaCapa(
            capa=c.capa,
            estado=c.estado,
            motivo=c.motivo,
        )
        for c in analisis.capas
    ]


def _ejecutar_analisis_en_segundo_plano(
    finca_id: int,
    validated: ValidatedGeometry,
    engine: Engine,
) -> None:
    """Ejecuta el cruce con Catastro y Red Natura 2000 sin bloquear la respuesta HTTP."""
    analisis = analizar_finca_validada(validated)
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with session_local() as db:
        stmt = (
            select(Finca)
            .where(Finca.id == finca_id)
            .options(
                selectinload(Finca.parcelas),
                selectinload(Finca.red_natura_2000),
                selectinload(Finca.capas),
            )
        )
        finca = db.scalar(stmt)
        if finca is None:
            return
        _aplicar_resultado_analisis(finca, analisis)
        db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Inicializa las tablas en PostgreSQL al arrancar la aplicación."""
    init_db()
    yield


def create_app(*, init_database: bool = True) -> FastAPI:
    """Factoría de la aplicación FastAPI (facilita pruebas aisladas y configuración limpia)."""
    settings = get_settings()

    app = FastAPI(
        title="Dendron — Plataforma de gestión forestal",
        version="0.2.0",
        description="API para el alta de fincas forestales, cruce catastral y Red Natura 2000.",
        lifespan=lifespan if init_database else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Devuelve siempre {"detail": "mensaje"} legible en español ante JSON o tipos inválidos."""
        errors = exc.errors()
        if errors:
            first = errors[0]
            err_type = first.get("type", "")
            loc = [str(part) for part in first.get("loc", []) if part != "body"]
            field_name = ".".join(loc)
            if err_type == "json_invalid":
                message = "El cuerpo de la petición no es un JSON válido."
            elif field_name:
                message = f"El campo «{field_name}» no tiene un valor válido."
            else:
                message = "Los datos enviados no tienen el formato esperado."
        else:
            message = "Los datos enviados no son válidos."
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": message},
        )

    @app.get("/health", tags=["sistema"])
    def healthcheck() -> dict[str, str]:
        """Comprobación básica de salud del servicio."""
        return {"status": "ok"}

    @app.post(
        "/fincas",
        response_model=FincaDetailOut,
        status_code=status.HTTP_201_CREATED,
        tags=["fincas"],
    )
    def crear_finca(
        payload: FincaCreateRequest,
        db: DbSession,
        background_tasks: BackgroundTasks,
        background: bool = Query(
            default=False,
            description="Si es true, guarda la finca al instante y ejecuta el cruce en segundo plano.",
        ),
    ) -> Finca:
        """Valida una finca, calcula superficie y cruces (o los delega en segundo plano) y la guarda."""
        nombre = (payload.nombre or "").strip()
        if not nombre:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Debes indicar un nombre para la finca.",
            )

        try:
            validated = validate_and_prepare_finca(payload.geometria, payload.crs)
        except GeoValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        assert payload.geometria is not None and payload.crs is not None
        finca = Finca(
            nombre=nombre,
            crs_origen=payload.crs.strip(),
            geometria_wkt=payload.geometria.strip(),
            geometria_geojson=geometry_to_geojson(validated.geometry_4258),
            superficie_ha=round(validated.area_ha, 4),
        )

        if background:
            capas_pendientes = [
                FincaCapa(
                    capa="catastro",
                    estado="pendiente",
                    motivo="Analizando parcelas catastrales en segundo plano...",
                )
            ]
            if get_settings().red_natura_enabled:
                capas_pendientes.append(
                    FincaCapa(
                        capa="red_natura_2000",
                        estado="pendiente",
                        motivo="Consultando espacios Red Natura 2000 en segundo plano...",
                    )
                )
            finca.capas = capas_pendientes
            db.add(finca)
            db.commit()
            db.refresh(finca)

            bind = db.get_bind()
            assert isinstance(bind, Engine)
            background_tasks.add_task(
                _ejecutar_analisis_en_segundo_plano,
                finca.id,
                validated,
                bind,
            )
            return finca

        analisis = analizar_finca_validada(validated)
        _aplicar_resultado_analisis(finca, analisis)
        db.add(finca)
        db.commit()
        db.refresh(finca)
        return finca

    @app.get(
        "/fincas",
        response_model=list[FincaListItem],
        status_code=status.HTTP_200_OK,
        tags=["fincas"],
    )
    def listar_fincas(db: DbSession) -> list[Finca]:
        """Devuelve el listado de fincas guardadas ordenadas de más reciente a más antigua."""
        stmt = select(Finca).order_by(Finca.id.desc())
        return list(db.scalars(stmt).all())

    @app.get(
        "/fincas/{finca_id}",
        response_model=FincaDetailOut,
        status_code=status.HTTP_200_OK,
        tags=["fincas"],
    )
    def obtener_finca(finca_id: int, db: DbSession) -> Finca:
        """Devuelve el detalle completo de una finca o 404 si no existe."""
        stmt = (
            select(Finca)
            .where(Finca.id == finca_id)
            .options(
                selectinload(Finca.parcelas),
                selectinload(Finca.red_natura_2000),
                selectinload(Finca.capas),
            )
        )
        finca = db.scalar(stmt)
        if finca is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No se encontró ninguna finca con el identificador {finca_id}.",
            )
        return finca

    @app.delete(
        "/fincas/{finca_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["fincas"],
    )
    def eliminar_finca(finca_id: int, db: DbSession) -> Response:
        """Elimina una finca guardada junto con sus parcelas, espacios y capas asociadas."""
        finca = db.get(Finca, finca_id)
        if finca is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No se encontró ninguna finca con el identificador {finca_id}.",
            )
        db.delete(finca)
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return app


app = create_app()
