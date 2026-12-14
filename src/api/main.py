"""FastAPI application factory and entry point."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.core.config import get_settings
from src.api.core.logging import configure_logging, get_logger
from src.api.dependencies import lifespan
from src.api.services.circuito import ativar_registro
from src.api.routes import consultas, health, reservas

log = get_logger(__name__)

settings = get_settings()


@asynccontextmanager
async def app_lifespan(app: FastAPI):
    """Application lifespan with startup/shutdown logic."""
    # Startup
    configure_logging()
    ativar_registro()
    log.info("Starting Agregador Combustíveis API on %s:%d", settings.host, settings.port)
    async with lifespan(app):
        yield
    # Shutdown
    log.info("Shutting down Agregador Combustíveis API")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Agregador de Combustíveis API",
        description=(
            "API REST para consulta de preços de combustíveis "
            "na Região Norte via agregador de postos distribuídos."
        ),
        version="1.0.0",
        lifespan=app_lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routers
    app.include_router(reservas.router)
    app.include_router(health.router)
    app.include_router(consultas.router)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "src.api.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.reload,
        log_level=settings.log_level.lower(),
    )