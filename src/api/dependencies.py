"""FastAPI dependency injection providers."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import Depends

from src.api.services.agregador_service import AgregadorService, get_agregador_service
from src.api.services.posto_client import PostoClient, criar_posto_client


# Global posto client instance
_posto_client: PostoClient | None = None


async def get_posto_client() -> PostoClient:
    """Dependency that provides the shared PostoClient instance."""
    global _posto_client
    if _posto_client is None:
        _posto_client = await criar_posto_client()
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
    _posto_client = await criar_posto_client()
    yield
    # Shutdown
    if _posto_client is not None:
        await _posto_client.__aexit__(None, None, None)
        _posto_client = None


def get_agregador_service_dep(posto_client: PostoClient = Depends(get_posto_client)) -> AgregadorService:
    """Dependency that provides AgregadorService with PostoClient."""
    return get_agregador_service(posto_client)