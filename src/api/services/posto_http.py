"""Servidor HTTP/REST de um Posto de Combustíveis (FastAPI).

Cada instância representa uma rede com pontos de venda em cidades da Região
Norte. A base de preços é carregada no startup e indexada por
(cidade_normalizada, combustível) para resposta em tempo constante.

Uso:
    python -m src.api.services.posto_http --nome A --porta 6001 --anp data/anp_posto_a.csv
    python -m src.api.services.posto_http --nome B --porta 6002 --anp data/anp_posto_b.csv
    python -m src.api.services.posto_http --nome C --porta 6003 --anp data/anp_posto_c.csv
    python -m src.api.services.posto_http --nome D --porta 6004 --anp data/anp_posto_d.csv

Opcional: `--latencia-ms N` injeta um atraso artificial em cada resposta,
usado para simular latência de rede nos experimentos.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware

from src import protocolo as p
from src.posto import carregar_base_precos
from src.api.schemas.consulta import (
    HealthResponse,
    PostoConsultaRequest,
    PostoResultado,
    SimulacaoPosto,
    SimulacaoUpdate,
)

log = logging.getLogger("posto_http")

# Estado global da aplicação (por instância/processo)
_base_precos: dict[tuple[str, str], float] = {}
_latencia_ms: int = 0
_indisponivel: bool = False
_nome_posto: str = ""


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan - startup/shutdown logic."""
    global _base_precos, _latencia_ms, _indisponivel, _nome_posto
    # Startup
    log.info("[%s] Posto HTTP iniciado — %d entradas na base", _nome_posto, len(_base_precos))
    yield
    # Shutdown
    log.info("[%s] Posto HTTP encerrado", _nome_posto)


def create_app(nome_posto: str, anp_csv: Path, latencia_ms: int) -> FastAPI:
    """Create and configure the FastAPI application for a posto."""
    global _base_precos, _latencia_ms, _indisponivel, _nome_posto

    _nome_posto = nome_posto
    _latencia_ms = latencia_ms
    _indisponivel = False
    _base_precos = carregar_base_precos(anp_csv)

    app = FastAPI(
        title=f"Posto {nome_posto} HTTP API",
        description=(
            f"API REST para consulta de preços de combustíveis "
            f"do Posto {nome_posto} (Região Norte)."
        ),
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", response_model=HealthResponse, tags=["health"])
    async def health_check() -> HealthResponse:
        """Health check endpoint."""
        return HealthResponse(service=f"posto-{nome_posto.lower()}-http")

    @app.get(
        "/api/consulta",
        response_model=PostoResultado,
        status_code=status.HTTP_200_OK,
        summary="Consultar preço de combustível (GET)",
        description=(
            "Consulta o preço de um combustível em uma cidade "
            "neste posto. Retorna preço e status."
        ),
    )
    async def consultar_get(
        combustivel: str = Query(..., description="Tipo de combustível"),
        cidade: str = Query(..., min_length=1, description="Nome da cidade"),
    ) -> PostoResultado:
        """Consulta via query parameters (GET)."""
        return await _processar_consulta(combustivel, cidade)

    @app.post(
        "/api/consulta",
        response_model=PostoResultado,
        status_code=status.HTTP_200_OK,
        summary="Consultar preço de combustível (POST)",
        description=(
            "Consulta o preço de um combustível em uma cidade "
            "neste posto via JSON body. Mantido para compatibilidade."
        ),
    )
    async def consultar_post(request: PostoConsultaRequest) -> PostoResultado:
        """Consulta via JSON body (POST)."""
        return await _processar_consulta(request.combustivel, request.cidade)

    @app.post(
        "/admin/indisponivel",
        status_code=status.HTTP_200_OK,
        summary="Marcar posto como indisponível",
        description="Simula indisponibilidade do posto (para testes de falha).",
    )
    async def set_indisponivel() -> dict[str, str]:
        """Marca o posto como indisponível."""
        global _indisponivel
        _indisponivel = True
        log.warning("[%s] Posto marcado como INDISPONÍVEL (simulação)", _nome_posto)
        return {"status": "indisponivel", "posto": _nome_posto}

    @app.post(
        "/admin/disponivel",
        status_code=status.HTTP_200_OK,
        summary="Marcar posto como disponível",
        description="Restaura disponibilidade do posto após simulação de falha.",
    )
    async def set_disponivel() -> dict[str, str]:
        """Marca o posto como disponível."""
        global _indisponivel
        _indisponivel = False
        log.info("[%s] Posto marcado como DISPONÍVEL (restaurado)", _nome_posto)
        return {"status": "disponivel", "posto": _nome_posto}

    @app.get(
        "/admin/simulacao",
        response_model=SimulacaoPosto,
        summary="Ler a simulação de falhas",
        description="Mostra se o posto está simulando indisponibilidade e o atraso artificial.",
    )
    async def get_simulacao() -> SimulacaoPosto:
        """Estado atual da simulação."""
        return SimulacaoPosto(
            posto=_nome_posto, indisponivel=_indisponivel, latencia_ms=_latencia_ms
        )

    @app.put(
        "/admin/simulacao",
        response_model=SimulacaoPosto,
        summary="Alterar a simulação de falhas",
        description=(
            "Atualização parcial: só os campos enviados mudam. "
            "`latencia_ms` vai de 0 a 60000."
        ),
    )
    async def put_simulacao(corpo: SimulacaoUpdate) -> SimulacaoPosto:
        """Liga ou desliga indisponibilidade e atraso artificial sem reiniciar o posto."""
        global _indisponivel, _latencia_ms
        if corpo.indisponivel is not None:
            _indisponivel = corpo.indisponivel
        if corpo.latencia_ms is not None:
            _latencia_ms = corpo.latencia_ms
        log.warning(
            "[%s] Simulação alterada: indisponivel=%s latencia_ms=%d",
            _nome_posto, _indisponivel, _latencia_ms,
        )
        return SimulacaoPosto(
            posto=_nome_posto, indisponivel=_indisponivel, latencia_ms=_latencia_ms
        )

    return app


async def _processar_consulta(combustivel: str, cidade: str) -> PostoResultado:
    """Processa uma consulta de preço, aplicando validações e latência."""
    global _indisponivel

    # Simula indisponibilidade se configurado
    if _indisponivel:
        log.warning("[%s] Requisição rejeitada — posto indisponível (simulado)", _nome_posto)
        return PostoResultado(
            posto=_nome_posto,
            preco=None,
            status=p.STATUS_INDISPONIVEL,
            mensagem="Posto indisponível (simulado)",
        )

    # Valida combustível
    if combustivel not in p.COMBUSTIVEIS:
        log.warning("[%s] Combustível inválido: %s", _nome_posto, combustivel)
        return PostoResultado(
            posto=_nome_posto,
            preco=None,
            status=p.STATUS_ERRO,
            mensagem=f"combustível inválido: {combustivel}",
        )

    # Valida cidade
    if not cidade or not cidade.strip():
        log.warning("[%s] Cidade vazia", _nome_posto)
        return PostoResultado(
            posto=_nome_posto,
            preco=None,
            status=p.STATUS_ERRO,
            mensagem="cidade ausente ou inválida",
        )

    # Aplica latência artificial se configurada
    # (asyncio.sleep: não trava o event loop, então /health e /admin seguem respondendo)
    if _latencia_ms > 0:
        await asyncio.sleep(_latencia_ms / 1000.0)

    # Normaliza cidade e busca preço
    cidade_norm = p.normalizar_cidade(cidade)
    preco = _base_precos.get((cidade_norm, combustivel))

    if preco is None:
        log.info("[%s] %s %s -> %s", _nome_posto, cidade_norm, combustivel, p.STATUS_NAO_ATENDIDA)
        return PostoResultado(
            posto=_nome_posto,
            preco=None,
            status=p.STATUS_NAO_ATENDIDA,
            mensagem=None,
        )

    log.info("[%s] %s %s -> %s (R$ %.2f)", _nome_posto, cidade_norm, combustivel, p.STATUS_SUCESSO, preco)
    return PostoResultado(
        posto=_nome_posto,
        preco=preco,
        status=p.STATUS_SUCESSO,
        mensagem=None,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor HTTP/REST de um posto de combustíveis.")
    parser.add_argument("--nome", required=True, help="Nome do posto (ex.: A, B, C, D)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--porta", type=int, required=True)
    parser.add_argument("--anp", type=Path, required=True, help="Caminho do CSV com o recorte da ANP")
    parser.add_argument("--latencia-ms", type=int, default=0, help="Atraso artificial por consulta (ms)")
    parser.add_argument("--log", default="INFO", help="Nível de log: DEBUG, INFO, WARNING, ERROR")
    args = parser.parse_args()

    logging.basicConfig(
        level=args.log,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )

    app = create_app(args.nome, args.anp, args.latencia_ms)

    log.info(
        "[%s] Iniciando servidor HTTP em %s:%d",
        args.nome, args.host, args.porta,
    )
    uvicorn.run(
        app,
        host=args.host,
        port=args.porta,
        log_level=args.log.lower(),
    )


if __name__ == "__main__":
    main()