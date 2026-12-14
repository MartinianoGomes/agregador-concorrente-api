"""Reservas simuladas e experimentos do agregador."""
import asyncio
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException

from src.api.core.config import get_settings
from src.api.dependencies import get_agregador_service_dep, get_posto_client
from src.api.schemas.consulta import ConsultaRequest, Controle, Disputa, Pedido, PostoConsultaRequest
from src.api.services.agregador_service import AgregadorService
from src.api.services.graficos import barras
from src.api.services.posto_client import PostoClient

router = APIRouter(prefix="/api", tags=["Reservas e experimentos"])
Posto = Literal["A", "B", "C", "D"]


async def encaminhar(cliente, posto, metodo, caminho, **kwargs):
    try:
        return await cliente.enviar(posto, metodo, caminho, **kwargs)
    except httpx.HTTPStatusError as erro:
        raise HTTPException(erro.response.status_code, "Operação recusada pelo posto") from erro
    except (httpx.HTTPError, ValueError, LookupError) as erro:
        raise HTTPException(503, "Sem confirmação do posto") from erro


@router.post("/postos/{posto}/reservas")
async def reservar(posto: Posto, pedido: Pedido, cliente: PostoClient = Depends(get_posto_client)):
    try:
        recibo = await encaminhar(cliente, posto, "POST", "/api/reservas", json=pedido.model_dump())
    except HTTPException as erro:
        if erro.status_code >= 500:
            erro.detail = "Sem confirmação. Repita no mesmo posto com o mesmo pedido_id."
        raise
    if recibo["status"] == "saldo_insuficiente":
        consulta = ConsultaRequest(cidade=pedido.cidade, combustivel=pedido.combustivel)
        resposta = await AgregadorService(cliente).executar_consulta(consulta)
        recibo["alternativas"] = [
            r for r in resposta.resultados
            if r.posto != posto and r.promocao_ativa and (r.litros_disponiveis or 0) >= pedido.litros
        ]
    return recibo


@router.get("/postos/{posto}/reservas")
async def historico(posto: Posto, cliente: PostoClient = Depends(get_posto_client)):
    return await encaminhar(cliente, posto, "GET", "/api/reservas")


def exigir_demo():
    if not get_settings().modo_demo:
        raise HTTPException(403, "Ative MODO_DEMO para simulações locais")


@router.put("/postos/{posto}/controle", dependencies=[Depends(exigir_demo)])
async def controlar(posto: Posto, dados: Controle, cliente: PostoClient = Depends(get_posto_client)):
    return await encaminhar(cliente, posto, "PUT", "/admin/controle", json=dados.model_dump())


@router.post("/postos/{posto}/disputa", dependencies=[Depends(exigir_demo)])
async def disputar(posto: Posto, dados: Disputa, cliente: PostoClient = Depends(get_posto_client)):
    async def enviar(litros):
        pedido = Pedido(pedido_id=uuid4().hex, cidade=dados.cidade,
                        combustivel=dados.combustivel, litros=litros)
        try:
            return await encaminhar(cliente, posto, "POST", "/api/reservas", json=pedido.model_dump())
        except HTTPException as erro:
            return dict(**pedido.model_dump(), status="sem_confirmacao", codigo=erro.status_code)

    pedidos = await asyncio.gather(*(enviar(n) for n in dados.litros))
    pedidos.sort(key=lambda r: r.get("ordem", float("inf")))
    return {
        "pedidos": pedidos,
        "grafico": barras("Saldo após cada pedido (L)", {
            str(r["ordem"]): r["litros_disponiveis"] for r in pedidos if "ordem" in r
        }),
    }


@router.post("/consultas/comparar")
async def comparar(dados: PostoConsultaRequest,
                   service: AgregadorService = Depends(get_agregador_service_dep)):
    resultados = {}
    for modo in ("sequencial", "concorrente"):
        consulta = ConsultaRequest(**dados.model_dump(), estrategia=modo)
        resultados[modo] = await service.executar_consulta(consulta)
    tempos = {modo: r.tempo_ms for modo, r in resultados.items()}
    return {"resultados": resultados, "grafico": barras("Duração total (ms)", tempos)}
