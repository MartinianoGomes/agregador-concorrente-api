"""Simulação de falhas nos postos, em tempo de execução, por um ponto único (o agregador)."""

import asyncio

from fastapi import APIRouter, Depends

from src.api.dependencies import get_posto_client, get_registro_eventos
from src.api.schemas.consulta import SimulacaoPostoEstado, SimulacaoRequest
from src.api.services.eventos import RegistroEventos
from src.api.services.posto_client import PostoClient

router = APIRouter(prefix="/api/simulacao", tags=["simulacao"])


@router.get(
    "",
    response_model=list[SimulacaoPostoEstado],
    summary="Ler a simulação de falhas dos postos",
    description=(
        "Mostra, para cada posto (A..D), se ele simula indisponibilidade e qual o atraso "
        "artificial. Um posto que não responde vem com `ok: false` e o motivo em `erro`."
    ),
)
async def ler_simulacao(
    posto_client: PostoClient = Depends(get_posto_client),
) -> list[SimulacaoPostoEstado]:
    """Consulta os 4 postos em paralelo."""
    resultados = await asyncio.gather(
        *(posto_client.obter_simulacao(p) for p in posto_client.postos)
    )
    return [SimulacaoPostoEstado(**r) for r in resultados]


@router.put(
    "",
    response_model=list[SimulacaoPostoEstado],
    summary="Alterar a simulação de falhas de um ou mais postos",
    description=(
        "Liga ou desliga indisponibilidade e atraso artificial (0 a 60000 ms) nos postos "
        "indicados, sem reiniciá-los. Informe ao menos um entre `indisponivel` e `latencia_ms`. "
        "Para restaurar tudo: todos os postos, `indisponivel: false` e `latencia_ms: 0`. "
        "Não passa por retry nem circuit breaker; responde 200 mesmo se algum posto estiver "
        "inalcançável (`ok: false`)."
    ),
)
async def alterar_simulacao(
    corpo: SimulacaoRequest,
    posto_client: PostoClient = Depends(get_posto_client),
    eventos: RegistroEventos = Depends(get_registro_eventos),
) -> list[SimulacaoPostoEstado]:
    """Aplica a simulação nos postos pedidos (sem duplicar, na ordem A..D)."""
    alvos = [p for p in posto_client.postos if p.nome in set(corpo.postos)]
    resultados = await asyncio.gather(
        *(posto_client.aplicar_simulacao(p, corpo.indisponivel, corpo.latencia_ms) for p in alvos)
    )
    for r in resultados:
        if r["ok"]:
            eventos.registrar(
                "simulacao",
                posto=r["posto"],
                indisponivel=r["indisponivel"],
                latencia_ms=r["latencia_ms"],
            )
    return [SimulacaoPostoEstado(**r) for r in resultados]
