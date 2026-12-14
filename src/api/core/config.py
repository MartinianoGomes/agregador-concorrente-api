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
    timeout_posto_s: float = 5.0
    timeout_client_s: float = 30.0

    # Tolerância a falhas (retry e circuit breaker por posto)
    retry_tentativas: int = 3
    retry_espera_s: float = 0.2
    cb_limite_falhas: int = 3
    cb_espera_s: float = 10.0

    # Registro de eventos (JSON Lines + buffer em memória). Caminho vazio = só memória.
    eventos_log_path: str = "resultados/logs/eventos.jsonl"
    eventos_memoria_max: int = 500

    # Consultas guardadas em memória (descarta a mais antiga ao passar do limite)
    consultas_max: int = 1000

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