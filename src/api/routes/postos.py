"""Rotas de observação dos postos (estado dos circuit breakers)."""

from fastapi import APIRouter, Depends

from src.api.dependencies import get_posto_client
from src.api.schemas.consulta import PostoEstado
from src.api.services.posto_client import PostoClient

router = APIRouter(prefix="/api/postos", tags=["postos"])


@router.get(
    "/estado",
    response_model=list[PostoEstado],
    summary="Estado do circuit breaker de cada posto",
    description=(
        "Lista, em ordem, o estado do circuito de cada posto: `closed` (normal), "
        "`open` (consultas recusadas sem chamar o posto) ou `half_open` (testando a "
        "recuperação com uma chamada)."
    ),
)
async def estado_dos_postos(
    posto_client: PostoClient = Depends(get_posto_client),
) -> list[PostoEstado]:
    """Devolve o snapshot de cada circuito."""
    return [
        PostoEstado(
            posto=e["posto"],
            estado=e["estado"].value,
            falhas_consecutivas=e["falhas_consecutivas"],
            proxima_tentativa_em_s=e["proxima_tentativa_em_s"],
        )
        for e in posto_client.estados()
    ]
