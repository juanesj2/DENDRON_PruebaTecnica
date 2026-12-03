"""Modelos relacionales de PostgreSQL para fincas, parcelas recortadas y estado de capas."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Finca(Base):
    """Finca forestal registrada en la plataforma."""

    __tablename__ = "fincas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(255), nullable=False)
    crs_origen: Mapped[str] = mapped_column(String(64), nullable=False)
    geometria_wkt: Mapped[str] = mapped_column(Text, nullable=False)
    geometria_geojson: Mapped[dict] = mapped_column(JSON, nullable=False)
    superficie_ha: Mapped[float] = mapped_column(Float, nullable=False)
    creada_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    parcelas: Mapped[list[FincaParcela]] = relationship(
        back_populates="finca",
        cascade="all, delete-orphan",
        order_by="desc(FincaParcela.ha_dentro)",
    )
    capas: Mapped[list[FincaCapa]] = relationship(
        back_populates="finca",
        cascade="all, delete-orphan",
        order_by="FincaCapa.id",
    )


class FincaParcela(Base):
    """Parcela catastral recortada por la intersección exacta con una finca."""

    __tablename__ = "finca_parcelas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finca_id: Mapped[int] = mapped_column(
        ForeignKey("fincas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    refcat: Mapped[str] = mapped_column(String(64), nullable=False)
    ha_dentro: Mapped[float] = mapped_column(Float, nullable=False)
    pct_finca: Mapped[float] = mapped_column(Float, nullable=False)
    pct_parcela: Mapped[float] = mapped_column(Float, nullable=False)
    geometria_geojson: Mapped[dict] = mapped_column(JSON, nullable=False)

    finca: Mapped[Finca] = relationship(back_populates="parcelas")


class FincaCapa(Base):
    """Resultado de consultar una capa externa (por ejemplo, catastro) para una finca."""

    __tablename__ = "finca_capas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finca_id: Mapped[int] = mapped_column(
        ForeignKey("fincas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    capa: Mapped[str] = mapped_column(String(64), nullable=False)
    estado: Mapped[str] = mapped_column(String(32), nullable=False)
    motivo: Mapped[str | None] = mapped_column(Text, nullable=True)

    finca: Mapped[Finca] = relationship(back_populates="capas")
