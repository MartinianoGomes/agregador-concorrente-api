"""Health check routes."""

from fastapi import APIRouter

from src.api.schemas.consulta import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Health check endpoint."""
    return HealthResponse()