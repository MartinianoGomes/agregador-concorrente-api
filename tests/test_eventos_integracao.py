"""Eventos gerados pelo PostoClient, pelo CircuitBreaker e pelo AgregadorService."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from src.api.schemas.consulta import ConsultaRequest, PostoResultado
from src.api.services.agregador_service import AgregadorService
from src.api.services.consulta_store import ConsultaStore
from src.api.services.eventos import RegistroEventos
from src.api.services.posto_client import PostoClient, PostoConfig
from src.api.services.resiliencia import ResilienciaConfig
from tests.test_api_resultados import FakePostoClient
from tests.test_posto_client_resiliencia import FakeRelogio, Posto, ok

SEM_RETRY = ResilienciaConfig(retry_tentativas=1, cb_limite_falhas=3, cb_espera_s=10.0)


def cliente_com_eventos(
    handler,
    eventos: RegistroEventos,
    config: ResilienciaConfig | None = None,
    relogio: FakeRelogio | None = None,
) -> PostoClient:
    async def sem_espera(_: float) -> None:
        return None

    return PostoClient(
        postos=[PostoConfig("A", "http://posto-a")],
        config=config or ResilienciaConfig(),
        transport=httpx.MockTransport(handler),
        relogio=relogio or FakeRelogio(),
        dormir=sem_espera,
        eventos=eventos,
    )


def consultar(cliente: PostoClient, vezes: int = 1) -> list[PostoResultado]:
    async def _rodar():
        async with cliente:
            return [
                await cliente._make_request(cliente.postos[0], "etanol", "Belém")
                for _ in range(vezes)
            ]

    return asyncio.run(_rodar())


def tipos(eventos: RegistroEventos, tipo: str) -> list[dict]:
    return list(reversed(eventos.recentes(tipo=tipo, limite=500)))  # do mais antigo ao mais novo


def test_tentativa_registra_cada_tentativa():
    eventos = RegistroEventos()
    consultar(cliente_com_eventos(Posto(httpx.ConnectError("x")), eventos))
    ts = tipos(eventos, "tentativa")
    assert [(e["tentativa"], e["de"]) for e in ts] == [(1, 3), (2, 3), (3, 3)]
    for e in ts:
        assert e["posto"] == "A"
        assert e["resultado"] == "indisponivel"
        assert e["erro"] == "Connection refused"
        assert e["timeout"] is False
        assert isinstance(e["tempo_ms"], float)
        assert e["cidade"] == "Belém"
        assert e["combustivel"] == "etanol"


def test_timeout_marca_o_campo_timeout():
    eventos = RegistroEventos()
    consultar(cliente_com_eventos(Posto(httpx.ReadTimeout("x")), eventos))
    (e,) = tipos(eventos, "tentativa")
    assert e["timeout"] is True
    assert e["resultado"] == "timeout"


def test_sucesso_nao_tem_erro():
    eventos = RegistroEventos()
    consultar(cliente_com_eventos(Posto(ok()), eventos))
    (e,) = tipos(eventos, "tentativa")
    assert e["resultado"] == "sucesso"
    assert e["erro"] is None
    assert e["timeout"] is False


def test_mudanca_de_circuito_vira_evento():
    eventos = RegistroEventos()
    relogio = FakeRelogio()
    posto = Posto(httpx.ConnectError("x"))
    cliente = cliente_com_eventos(posto, eventos, SEM_RETRY, relogio)

    async def cenario():
        async with cliente:
            a = cliente.postos[0]
            for _ in range(3):
                await cliente._make_request(a, "etanol", "Belém")
            posto.respostas = [ok()]  # o posto voltou
            relogio.t = 10.0
            await cliente._make_request(a, "etanol", "Belém")

    asyncio.run(cenario())
    transicoes = [(e["de"], e["para"]) for e in tipos(eventos, "circuito")]
    assert transicoes == [("closed", "open"), ("open", "half_open"), ("half_open", "closed")]
    assert tipos(eventos, "circuito")[0]["falhas_consecutivas"] == 3
    assert tipos(eventos, "circuito")[0]["posto"] == "A"


def test_consulta_bloqueada_vira_evento():
    eventos = RegistroEventos()
    cliente = cliente_com_eventos(Posto(httpx.ConnectError("x")), eventos, SEM_RETRY)
    consultar(cliente, vezes=4)
    assert len(tipos(eventos, "tentativa")) == 3  # a 4ª não chamou o posto
    (b,) = tipos(eventos, "bloqueada")
    assert b["posto"] == "A"
    assert b["erro"] == "circuito aberto"


def test_erro_de_escrita_nao_quebra_a_consulta(tmp_path: Path):
    eventos = RegistroEventos(tmp_path)  # um diretório: toda escrita falha
    (resultado,) = consultar(cliente_com_eventos(Posto(ok()), eventos))
    assert resultado.status == "sucesso"
    assert len(eventos.recentes(tipo="tentativa")) == 1  # a memória continua registrando


def executar(respostas: list[PostoResultado], eventos: RegistroEventos):
    service = AgregadorService(FakePostoClient(respostas), ConsultaStore(), eventos)
    request = ConsultaRequest(combustivel="etanol", cidade="Belém", estrategia="concorrente")
    return asyncio.run(service.executar_consulta(request))


def p(posto: str, status: str, preco: float | None = None) -> PostoResultado:
    return PostoResultado(posto=posto, preco=preco, status=status)


def test_evento_consulta_com_resultado_completo():
    eventos = RegistroEventos()
    resposta = executar(
        [p("A", "sucesso", 6.19), p("B", "sucesso", 6.09), p("C", "nao_atendida"), p("D", "timeout")],
        eventos,
    )
    (e,) = tipos(eventos, "consulta")
    assert e["consulta_id"] == resposta.consulta_id
    assert (e["cidade"], e["combustivel"], e["estrategia"]) == ("Belém", "etanol", "concorrente")
    assert e["sucessos"] == 2
    assert e["indisponiveis"] == [
        {"posto": "C", "status": "nao_atendida"},
        {"posto": "D", "status": "timeout"},
    ]
    assert e["parcial"] is True
    assert e["tempo_ms"] == resposta.tempo_ms


def test_nao_atendida_nao_conta_como_parcial():
    eventos = RegistroEventos()
    executar(
        [p("A", "sucesso", 6.0), p("B", "sucesso", 6.1), p("C", "nao_atendida"), p("D", "sucesso", 6.2)],
        eventos,
    )
    assert tipos(eventos, "consulta")[0]["parcial"] is False


def test_todos_indisponiveis_nao_e_parcial():
    eventos = RegistroEventos()
    executar([p(n, "timeout") for n in "ABCD"], eventos)
    (e,) = tipos(eventos, "consulta")
    assert e["sucessos"] == 0
    assert e["parcial"] is False
