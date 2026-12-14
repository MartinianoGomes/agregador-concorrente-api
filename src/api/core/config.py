"""Centralized configuration using Pydantic Settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    reload: bool = False

    # Posto service URLs
    posto_a_url: str = "http://localhost:6001"
    posto_b_url: str = "http://localhost:6002"
    posto_c_url: str = "http://localhost:6003"
    posto_d_url: str = "http://localhost:6004"

    # Timeouts
    timeout_posto_s: float = Field(1.0, gt=0)
    pausa_circuito_s: float = Field(5.0, gt=0)
    modo_demo: bool = False
    timeout_client_s: float = 30.0

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Protocol constants (from src.protocolo)
    combustiveis: tuple[str, ...] = (
        "gasolina_comum",
        "gasolina_aditivada",
        "etanol",
        "diesel_s10",
    )
    estrategias: tuple[str, ...] = ("sequencial", "concorrente")

    @property
    def posto_urls(self) -> dict[str, str]:
        """Return posto URLs as a dictionary."""
        return {
            "A": self.posto_a_url,
            "B": self.posto_b_url,
            "C": self.posto_c_url,
            "D": self.posto_d_url,
        }


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()