"""Configuración centralizada de la aplicación basada en variables de entorno."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Permite cargar el fichero .env desde la raíz del repositorio o desde backend/
_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
_LOCAL_ENV = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    """Variables de configuración de la aplicación."""

    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV, _LOCAL_ENV),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://dendron:dendron@localhost:5432/dendron_fincas"
    catastro_wfs_url: str = "http://ovc.catastro.meh.es/INSPIRE/wfsCP.aspx"
    catastro_timeout_seconds: float = 15.0

    # Capa opcional: Red Natura 2000 (WFS oficial del IEPNB / MITECO)
    red_natura_wfs_url: str = "https://iepnb.gob.es/geoserver/RN2000/ows"
    red_natura_timeout_seconds: float = 15.0
    red_natura_enabled: bool = True

    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origins_list(self) -> list[str]:
        """Devuelve la lista de orígenes permitidos para CORS."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


def get_settings() -> Settings:
    """Crea una instancia fresca de Settings leyendo las variables de entorno actuales.

    Evitar un singleton cacheado facilita sobreescribir CATASTRO_WFS_URL y
    RED_NATURA_WFS_URL en tests y en las comprobaciones automáticas.
    """
    return Settings()
