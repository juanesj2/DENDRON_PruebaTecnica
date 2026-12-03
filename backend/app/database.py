"""Conexión a PostgreSQL con SQLAlchemy 2.0 y gestión de sesiones."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Clase base para los modelos ORM de SQLAlchemy."""


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Devuelve el engine de SQLAlchemy configurado desde DATABASE_URL."""
    global _engine, _session_factory
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(settings.database_url, pool_pre_ping=True)
        _session_factory = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Devuelve la factoría de sesiones asociada al engine actual."""
    if _session_factory is None:
        get_engine()
    assert _session_factory is not None
    return _session_factory


def init_db() -> None:
    """Crea las tablas en base de datos si todavía no existen."""
    # Importar modelos aquí garantiza que estén registrados en Base.metadata
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=get_engine())


def get_db() -> Generator[Session, None, None]:
    """Dependencia de FastAPI que abre y cierra una sesión de base de datos por petición."""
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()
