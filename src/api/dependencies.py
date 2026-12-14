"""FastAPI dependency injection providers."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import Depends

from src.api.core.config import get_settings
from src.api.services.agregador_service import AgregadorService, get_agregador_service
from src.api.services.consulta_store import ConsultaStore
from src.api.services.eventos import RegistroEventos
from src.api.services.posto_client import PostoClient, criar_posto_client


# Global posto client instance
_posto_client: PostoClient | None = None


async def get_posto_client() -> PostoClient:
    """Dependency that provides the shared PostoClient instance."""
    global _posto_client
    if _posto_client is None:
        _posto_client = await criar_posto_client(get_registro_eventos())
    return _posto_client


async def close_posto_client() -> None:
    """Close the global PostoClient on shutdown."""
    global _posto_client
    if _posto_client is not None:
        await _posto_client.__aexit__(None, None, None)
        _posto_client = None


@asynccontextmanager
async def lifespan(app) -> AsyncGenerator[None, None]:
    """Application lifespan manager."""
    # Startup
    global _posto_client
    _posto_client = await criar_posto_client(get_registro_eventos())
    yield
    # Shutdown
    if _posto_client is not None:
        await _posto_client.__aexit__(None, None, None)
        _posto_client = None


_registro_eventos: RegistroEventos | None = None


def get_registro_eventos() -> RegistroEventos:
    """Dependency that provides the single RegistroEventos."""
    global _registro_eventos
    if _registro_eventos is None:
        settings = get_settings()
        caminho = Path(settings.eventos_log_path) if settings.eventos_log_path else None
        _registro_eventos = RegistroEventos(caminho, settings.eventos_memoria_max)
    return _registro_eventos


_consulta_store: ConsultaStore | None = None


def get_consulta_store() -> ConsultaStore:
    """Dependency that provides the single in-memory ConsultaStore."""
    global _consulta_store
    if _consulta_store is None:
        _consulta_store = ConsultaStore(max_itens=get_settings().consultas_max)
    return _consulta_store


def get_agregador_service_dep(
    posto_client: PostoClient = Depends(get_posto_client),
    store: ConsultaStore = Depends(get_consulta_store),
    eventos: RegistroEventos = Depends(get_registro_eventos),
) -> AgregadorService:
    """Dependency that provides AgregadorService with PostoClient, ConsultaStore and eventos."""
    return get_agregador_service(posto_client, store, eventos)