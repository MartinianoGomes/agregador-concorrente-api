"""Consulta routes for fuel price queries."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.schemas.consulta import (
    ConsultaRequest,
    ConsultaResponse,
    IndiceItem,
    PivotPostoResponse,
)
from src.api.dependencies import get_agregador_service_dep, get_consulta_store
from src.api.services.agregador_service import AgregadorService
from src.api.services.consulta_store import ConsultaStore
from src.protocolo import (
    COMBUSTIVEIS,
    ESTRATEGIAS,
    OP_CONSULTAR,
    validar_requisicao_consulta,
)

router = APIRouter(prefix="/api/consultas", tags=["consultas"])


@router.get(
    "/indice",
    response_model=list[IndiceItem],
    summary="Listar consultas guardadas por cidade e combustível",
    description=(
        "Índice em memória das consultas já feitas, da mais recente para a mais antiga. "
        "A cidade é comparada sem acento e sem diferença de caixa."
    ),
)
async def listar_indice(
    cidade: str = Query(..., min_length=1, description="Nome da cidade"),
    combustivel: str = Query(..., description="Tipo de combustível"),
    store: ConsultaStore = Depends(get_consulta_store),
) -> list[IndiceItem]:
    """Lista as consultas guardadas para a chave (cidade normalizada, combustível)."""
    if combustivel not in COMBUSTIVEIS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"combustível inválido: {combustivel!r}",
        )
    return [
        IndiceItem(
            consulta_id=r.consulta_id,
            estrategia=r.consulta.estrategia,
            menor_preco=r.menor_preco,
            tempo_ms=r.tempo_ms,
            criada_em=r.criada_em,
        )
        for r in store.listar(cidade, combustivel)
    ]


@router.get(
    "/{consulta_id}/resultados",
    response_model=ConsultaResponse | PivotPostoResponse,
    summary="Reler o resultado de uma consulta guardada",
    description=(
        "Devolve a consulta pelo id. Com `?pivot=posto`, devolve o resultado "
        "reorganizado por posto. 404 se o id não existe ou já foi descartado."
    ),
)
async def obter_resultados(
    consulta_id: str,
    pivot: Literal["posto"] | None = Query(default=None, description="Reorganiza por posto"),
    store: ConsultaStore = Depends(get_consulta_store),
) -> ConsultaResponse | PivotPostoResponse:
    """Lê uma consulta guardada, opcionalmente pivotada por posto."""
    resp = store.obter(consulta_id)
    if resp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"consulta não encontrada: {consulta_id!r}",
        )
    if pivot is None:
        return resp
    todos = sorted([*resp.resultados, *resp.indisponiveis], key=lambda r: r.posto)
    return PivotPostoResponse(
        consulta_id=resp.consulta_id,
        consulta=resp.consulta,
        por_posto={r.posto: r for r in todos},
        menor_preco=resp.menor_preco,
        criada_em=resp.criada_em,
    )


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