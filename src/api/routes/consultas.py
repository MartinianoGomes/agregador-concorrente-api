"""Consulta routes for fuel price queries."""

from fastapi import APIRouter, Depends, HTTPException, status

from src.api.schemas.consulta import ConsultaRequest, ConsultaResponse
from src.api.dependencies import get_agregador_service_dep
from src.api.services.agregador_service import AgregadorService

router = APIRouter(prefix="/api/consultas", tags=["consultas"])


@router.post(
    "/combinar",
    response_model=ConsultaResponse,
    status_code=status.HTTP_200_OK,
    summary="Consultar preços de combustível nos postos",
    description=(
        "Consulta os preços de um combustível em uma cidade "
        "nos quatro postos (A, B, C, D) usando a estratégia indicada."
    ),
)
async def combinar_precos(
    request: ConsultaRequest,
    service: AgregadorService = Depends(get_agregador_service_dep),
) -> ConsultaResponse:
    """
    Combina preços de combustíveis de múltiplos postos.

    - **combustivel**: Tipo de combustível (gasolina_comum, gasolina_aditivada, etanol, diesel_s10)
    - **cidade**: Nome da cidade na Região Norte
    - **estrategia**: "sequencial" ou "concorrente" (padrão: concorrente)

    Retorna ranking ordenado por preço, postos indisponíveis e menor preço encontrado.
    """
    try:
        return await service.executar_consulta(request)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erro interno ao processar consulta: {str(e)}",
        )