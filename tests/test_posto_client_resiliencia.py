"""Testes de retry, circuit breaker e isolamento de falhas do PostoClient (sem rede real)."""

from __future__ import annotations

import asyncio
from typing import Callable

import httpx

from src.api.services.posto_client import PostoClient, PostoConfig
from src.api.services.resiliencia import EstadoCircuito, ResilienciaConfig

SUCESSO = {"posto": "A", "preco": 6.19, "status": "sucesso"}


class FakeRelogio:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class Posto:
    """Handler do MockTransport que conta as requisições e segue um roteiro."""

    def __init__(self, *respostas) -> None:
        # cada item: uma exceção a levantar, um httpx.Response, ou um callable(request)
        self.respostas = list(respostas)
        self.requisicoes = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requisicoes += 1
        item = self.respostas[0] if len(self.respostas) == 1 else self.respostas.pop(0)
        if callable(item):
            item = item(request)
        if isinstance(item, Exception):
            raise item
        return item


def ok(corpo: dict | None = None) -> httpx.Response:
    return httpx.Response(200, json=corpo or SUCESSO)


def novo_cliente(
    handler: Callable[[httpx.Request], httpx.Response],
    config: ResilienciaConfig | None = None,
    relogio: Callable[[], float] | None = None,
    postos: list[PostoConfig] | None = None,
) -> tuple[PostoClient, list[float]]:
    esperas: list[float] = []

    async def dormir(segundos: float) -> None:
        esperas.append(segundos)

    cliente = PostoClient(
        postos=postos or [PostoConfig("A", "http://posto-a")],
        config=config or ResilienciaConfig(),
        transport=httpx.MockTransport(handler),
        relogio=relogio or FakeRelogio(),
        dormir=dormir,
    )
    return cliente, esperas


def consultar_uma_vez(cliente: PostoClient, vezes: int = 1):
    async def _rodar():
        async with cliente:
            return [
                await cliente._make_request(cliente.postos[0], "etanol", "Belém")
                for _ in range(vezes)
            ]

    resultados = asyncio.run(_rodar())
    return resultados[0] if vezes == 1 else resultados


class TestRetry:
    def test_caminho_feliz_uma_requisicao_sem_espera(self):
        posto = Posto(ok())
        cliente, esperas = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert (r.status, r.preco) == ("sucesso", 6.19)
        assert posto.requisicoes == 1
        assert esperas == []

    def test_conexao_recusada_repete_com_espera_crescente(self):
        posto = Posto(httpx.ConnectError("x"))
        cliente, esperas = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert r.status == "indisponivel"
        assert posto.requisicoes == 3
        assert esperas == [0.2, 0.4]

    def test_http_5xx_repete(self):
        posto = Posto(httpx.Response(503))
        cliente, _ = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert r.status == "erro"
        assert r.mensagem == "HTTP 503"
        assert posto.requisicoes == 3

    def test_recupera_na_segunda_tentativa(self):
        posto = Posto(httpx.ConnectError("x"), ok())
        cliente, esperas = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert r.status == "sucesso"
        assert posto.requisicoes == 2
        assert esperas == [0.2]

    def test_timeout_nao_repete(self):
        posto = Posto(httpx.ReadTimeout("x"))
        cliente, esperas = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert r.status == "timeout"
        assert posto.requisicoes == 1
        assert esperas == []

    def test_http_4xx_nao_repete(self):
        posto = Posto(httpx.Response(422))
        cliente, _ = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert r.status == "erro"
        assert posto.requisicoes == 1

    def test_nao_atendida_nao_repete(self):
        posto = Posto(ok({"posto": "A", "status": "nao_atendida"}))
        cliente, _ = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert r.status == "nao_atendida"
        assert posto.requisicoes == 1

    def test_indisponivel_simulado_repete(self):
        posto = Posto(ok({"posto": "A", "status": "indisponivel"}))
        cliente, _ = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert r.status == "indisponivel"
        assert posto.requisicoes == 3

    def test_uma_tentativa_desliga_o_retry(self):
        posto = Posto(httpx.ConnectError("x"))
        cliente, esperas = novo_cliente(posto, ResilienciaConfig(retry_tentativas=1))
        consultar_uma_vez(cliente)
        assert posto.requisicoes == 1
        assert esperas == []


SEM_RETRY = ResilienciaConfig(retry_tentativas=1, cb_limite_falhas=3, cb_espera_s=10.0)


def estado(cliente: PostoClient, nome: str = "A") -> dict:
    return cliente.breakers[nome].snapshot()


class TestCircuitBreaker:
    def test_circuito_abre_e_para_de_chamar_o_posto(self):
        posto = Posto(httpx.ConnectError("x"))
        cliente, _ = novo_cliente(posto, SEM_RETRY)
        resultados = consultar_uma_vez(cliente, vezes=4)
        assert posto.requisicoes == 3
        assert resultados[3].status == "indisponivel"
        assert resultados[3].mensagem == "circuito aberto"
        assert estado(cliente)["estado"] == EstadoCircuito.OPEN

    def test_breaker_conta_por_consulta_nao_por_tentativa(self):
        posto = Posto(httpx.ConnectError("x"))
        cliente, _ = novo_cliente(posto)  # 3 tentativas por consulta
        consultar_uma_vez(cliente)
        assert posto.requisicoes == 3
        snap = estado(cliente)
        assert snap["estado"] == EstadoCircuito.CLOSED
        assert snap["falhas_consecutivas"] == 1

    def test_timeout_abre_o_circuito(self):
        posto = Posto(httpx.ReadTimeout("x"))
        cliente, _ = novo_cliente(posto, SEM_RETRY)
        consultar_uma_vez(cliente, vezes=3)
        assert estado(cliente)["estado"] == EstadoCircuito.OPEN

    def test_resposta_valida_nao_abre_o_circuito(self):
        cliente, _ = novo_cliente(Posto(ok({"posto": "A", "status": "nao_atendida"})), SEM_RETRY)
        consultar_uma_vez(cliente, vezes=10)
        assert estado(cliente)["estado"] == EstadoCircuito.CLOSED
        assert estado(cliente)["falhas_consecutivas"] == 0

        cliente, _ = novo_cliente(Posto(httpx.Response(422)), SEM_RETRY)
        consultar_uma_vez(cliente, vezes=10)
        assert estado(cliente)["estado"] == EstadoCircuito.CLOSED
        assert estado(cliente)["falhas_consecutivas"] == 0

    def test_sucesso_no_meio_zera_a_contagem(self):
        falha, sucesso = httpx.ConnectError("x"), ok()
        posto = Posto(falha, falha, sucesso, falha)
        cliente, _ = novo_cliente(posto, SEM_RETRY)
        consultar_uma_vez(cliente, vezes=4)
        snap = estado(cliente)
        assert snap["estado"] == EstadoCircuito.CLOSED
        assert snap["falhas_consecutivas"] == 1

    def test_recuperacao_sem_reiniciar(self):
        relogio = FakeRelogio()
        posto = Posto(httpx.ConnectError("x"))
        cliente, _ = novo_cliente(posto, SEM_RETRY, relogio)

        async def cenario():
            async with cliente:
                a = cliente.postos[0]
                for _ in range(3):
                    await cliente._make_request(a, "etanol", "Belém")
                assert estado(cliente)["estado"] == EstadoCircuito.OPEN
                posto.respostas = [ok()]  # o posto voltou
                antes = posto.requisicoes
                # ainda dentro da espera: continua recusando, sem requisição
                r = await cliente._make_request(a, "etanol", "Belém")
                assert r.mensagem == "circuito aberto"
                assert posto.requisicoes == antes
                # passada a espera: HALF-OPEN faz a chamada de teste e fecha
                relogio.t = 10.0
                r = await cliente._make_request(a, "etanol", "Belém")
                assert r.status == "sucesso"
                assert estado(cliente)["estado"] == EstadoCircuito.CLOSED
                r = await cliente._make_request(a, "etanol", "Belém")
                assert r.status == "sucesso"

        asyncio.run(cenario())

    def test_half_open_com_falha_reabre(self):
        relogio = FakeRelogio()
        posto = Posto(httpx.ConnectError("x"))
        cliente, _ = novo_cliente(posto, SEM_RETRY, relogio)

        async def cenario():
            async with cliente:
                a = cliente.postos[0]
                for _ in range(3):
                    await cliente._make_request(a, "etanol", "Belém")
                relogio.t = 10.0
                r = await cliente._make_request(a, "etanol", "Belém")  # teste falha
                assert r.status == "indisponivel"
                assert posto.requisicoes == 4
                assert estado(cliente)["estado"] == EstadoCircuito.OPEN
                r = await cliente._make_request(a, "etanol", "Belém")
                assert r.mensagem == "circuito aberto"
                assert posto.requisicoes == 4

        asyncio.run(cenario())


class TestIsolamentoDeFalhas:
    def test_excecao_inesperada_vira_erro_do_posto(self):
        posto = Posto(RuntimeError("boom"))
        cliente, esperas = novo_cliente(posto)
        r = consultar_uma_vez(cliente)
        assert r.status == "erro"
        assert "RuntimeError" in r.mensagem
        assert posto.requisicoes == 1
        assert esperas == []
        assert estado(cliente)["falhas_consecutivas"] == 1

    def test_um_posto_com_excecao_nao_afeta_os_outros(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "posto-a":
                raise RuntimeError("boom")
            nome = request.url.host[-1].upper()
            return httpx.Response(200, json={"posto": nome, "preco": 6.0, "status": "sucesso"})

        postos = [PostoConfig(n, f"http://posto-{n.lower()}") for n in "ABCD"]
        for concorrente in (True, False):
            cliente, _ = novo_cliente(handler, postos=postos)

            async def cenario():
                async with cliente:
                    return await cliente.consultar_todos("etanol", "Belém", concorrente=concorrente)

            resultados = asyncio.run(cenario())
            assert [r.posto for r in resultados] == ["A", "B", "C", "D"]
            assert resultados[0].status == "erro"
            assert [r.status for r in resultados[1:]] == ["sucesso"] * 3

    def test_estados_lista_todos_os_postos_em_ordem(self):
        postos = [PostoConfig(n, f"http://posto-{n.lower()}") for n in "ABCD"]
        cliente, _ = novo_cliente(Posto(ok()), postos=postos)
        estados = cliente.estados()
        assert [e["posto"] for e in estados] == ["A", "B", "C", "D"]
        assert all(e["estado"] == EstadoCircuito.CLOSED for e in estados)
