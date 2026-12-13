"""Consulta routes for fuel price queries."""

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.schemas.consulta import ConsultaRequest, ConsultaResponse
from src.api.dependencies import get_agregador_service_dep
from src.api.services.agregador_service import AgregadorService
from src.protocolo import (
    COMBUSTIVEIS,
    ESTRATEGIAS,
    OP_CONSULTAR,
    validar_requisicao_consulta,
)

router = APIRouter(prefix="/api/consultas", tags=["consultas"])


@router.get(
    "/combinar",
    response_model=ConsultaResponse,
    status_code=status.HTTP_200_OK,
    summary="Consultar preços via query params (GET)",
    description=(
        "Consulta os preços de um combustível em uma cidade "
        "nos quatro postos (A, B, C, D) usando a estratégia indicada. "
        "Aceita parâmetros via query string para integração simples."
    ),
)
async def combinar_precos_get(
    combustivel: str = Query(..., description="Tipo de combustível"),
    cidade: str = Query(..., min_length=1, description="Nome da cidade na Região Norte"),
    estrategia: str = Query(default="concorrente", description="Estratégia: sequencial ou concorrente"),
    service: AgregadorService = Depends(get_agregador_service_dep),
) -> ConsultaResponse:
    """
    Combina preços de combustíveis de múltiplos postos (GET com query params).

    - **combustivel**: gasolina_comum, gasolina_aditivada, etanol, diesel_s10
    - **cidade**: Nome da cidade (ex.: Belém, Manaus, Porto Velho)
    - **estrategia**: "sequencial" ou "concorrente" (padrão: concorrente)

    Retorna ranking ordenado por preço, postos indisponíveis e menor preço encontrado.
    """
    # Reutiliza validação do protocolo (single source of truth)
    msg = {
        "operacao": OP_CONSULTAR,
        "combustivel": combustivel,
        "cidade": cidade,
        "estrategia": estrategia,
    }
    ok, erro = validar_requisicao_consulta(msg)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=erro,
        )

    request = ConsultaRequest(
        combustivel=combustivel,  # type: ignore[arg-type]
        cidade=cidade,
        estrategia=estrategia,  # type: ignore[arg-type]
    )

    try:
        return await service.executar_consulta(request)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erro interno ao processar consulta: {str(e)}",
        )


@router.post(
    "/combinar",
    response_model=ConsultaResponse,
    status_code=status.HTTP_200_OK,
    summary="Consultar preços de combustível nos postos (POST JSON)",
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
    Combina preços de combustíveis de múltiplos postos (POST com JSON body).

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