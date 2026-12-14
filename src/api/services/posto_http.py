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

import argparse
import asyncio
import logging
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query

from src.posto import carregar_ofertas
from src.protocolo import COMBUSTIVEIS
from src.api.schemas.consulta import (
    Controle, HealthResponse, Pedido, PostoConsultaRequest, PostoResultado,
)
from src.api.services.promocoes import Promocoes, capacidade

log = logging.getLogger("posto_http")


def create_app(nome_posto: str, anp_csv: Path, latencia_ms: int) -> FastAPI:
    app = FastAPI(title=f"Posto {nome_posto} HTTP API")
    controle = Controle(latencia_ms=latencia_ms)
    ate = 0.0

    def fora():
        return controle.indisponivel and (not ate or time.monotonic() < ate)

    estoque = Promocoes(nome_posto, carregar_ofertas(anp_csv), capacidade(nome_posto))

    @app.get("/health")
    async def health_check() -> HealthResponse:
        return HealthResponse(service=f"posto-{nome_posto.lower()}-http")

    @app.get("/api/consulta")
    async def consultar_get(combustivel: str, cidade: str = Query(min_length=1)) -> PostoResultado:
        if combustivel not in COMBUSTIVEIS or not cidade.strip():
            return PostoResultado(posto=nome_posto, status="erro", mensagem="Consulta inválida")
        await asyncio.sleep(controle.latencia_ms / 1000)
        if fora():
            return PostoResultado(posto=nome_posto, status="indisponivel")
        return PostoResultado(**estoque.consultar(cidade, combustivel))

    @app.post("/api/consulta")
    async def consultar_post(request: PostoConsultaRequest) -> PostoResultado:
        return await consultar_get(request.combustivel, request.cidade)

    @app.post("/api/reservas")
    async def reservar(pedido: Pedido):
        await asyncio.sleep(controle.latencia_ms / 1000)
        if fora():
            raise HTTPException(503, "Posto indisponível")
        try:
            return estoque.reservar(**pedido.model_dump())
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/reservas")
    async def listar():
        if fora():
            raise HTTPException(503, "Posto indisponível")
        return estoque.historico()

    @app.put("/admin/controle")
    async def configurar(novo: Controle):
        nonlocal controle, ate
        ate = time.monotonic()+novo.duracao_s if novo.duracao_s else 0
        controle = novo
        return controle

    @app.post("/admin/indisponivel")
    async def desligar():
        nonlocal ate
        ate = 0
        controle.indisponivel = True
        return {"posto": nome_posto, "status": "indisponivel"}

    @app.post("/admin/disponivel")
    async def ligar():
        controle.indisponivel = False
        return {"posto": nome_posto, "status": "disponivel"}

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor HTTP/REST de um posto de combustíveis.")
    parser.add_argument("--nome", required=True, help="Nome do posto (ex.: A, B, C, D)")
    parser.add_argument("--host", default="127.0.0.1")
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