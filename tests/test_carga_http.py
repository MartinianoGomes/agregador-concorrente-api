"""Testes de concorrência, atraso e confirmação pelo HTTP de laboratório."""
import asyncio
import unittest

from experimentos.carga_http import (
    CONSULTA, disputar, medir_grupo, resumir, simultaneos, testar_reenvio as reenviar,
)
from experimentos.trabalho2 import http, laboratorio
from src.api.services.circuito import Circuito


class TestMetricas(unittest.TestCase):
    def test_separa_retorno_parcial_vazio_e_erro_de_transporte(self):
        linhas = [
            dict(http=200, ofertas=4, total_ms=i, http_ms=i, retries=0,
                 timeouts=0, bloqueios=0, sondagens=0)
            for i in range(20, 0, -1)
        ]
        linhas[0].update(ofertas=2, timeouts=2, retries=1)
        linhas[1].update(ofertas=0, bloqueios=4)
        linhas[2].update(http=0, ofertas=0)
        resumo = resumir(linhas, 2)
        self.assertEqual(resumo["completas"], 17)
        self.assertEqual(resumo["parciais"], 1)
        self.assertEqual(resumo["vazias"], 1)
        self.assertEqual(resumo["erros"], 1)
        self.assertEqual(resumo["respostas_s"], 9.5)
        self.assertEqual(resumo["p95_ms"], 19)
        self.assertEqual(resumo["mediana_ms"], 10.5)
        self.assertEqual(resumo["timeouts"], 2)
        self.assertEqual(resumo["retries"], 1)
        self.assertEqual(resumo["bloqueios"], 4)

    def test_limites_de_clientes(self):
        for quantidade in (0, -2, True, 3.5, 101):
            with self.subTest(usuarios=quantidade), self.assertRaises(ValueError):
                simultaneos(quantidade, lambda i: i)


class TestSondagens(unittest.IsolatedAsyncioTestCase):
    async def test_cem_clientes_compartilham_uma_sondagem(self):
        circuito = Circuito("A")
        circuito.ate = -1
        liberar = asyncio.Event()
        inicio = asyncio.Event()

        async def chamada():
            inicio.set()
            await liberar.wait()
            return {"posto": "A", "status": "sucesso"}

        primeira = asyncio.create_task(circuito.consultar(chamada, 5))
        await asyncio.wait_for(inicio.wait(), 2)
        try:
            outras = await asyncio.gather(*(circuito.consultar(chamada, 1) for _ in range(99)))
            self.assertTrue(all(r["tentativas"] == [] for r in outras))
            self.assertEqual(circuito.estado, "HALF-OPEN")
        finally:
            liberar.set()
            resultado = await primeira
        self.assertEqual(resultado["tentativas"][0]["evento"], "recuperacao")
        self.assertEqual(circuito.estado, "CLOSED")

    async def test_resposta_antiga_nao_fecha_circuito_que_abriu_durante_a_consulta(self):
        circuito = Circuito("D")
        liberar = asyncio.Event()
        inicio = asyncio.Event()

        async def lenta():
            inicio.set()
            await liberar.wait()
            return {"posto": "D", "status": "sucesso"}

        async def indisponivel():
            return {"posto": "D", "status": "indisponivel"}

        pendente = asyncio.create_task(circuito.consultar(lenta, 3))
        await asyncio.wait_for(inicio.wait(), 2)
        await circuito.consultar(indisponivel, 1)
        liberar.set()
        resultado = await pendente
        self.assertEqual(resultado["status"], "sucesso")
        self.assertEqual(circuito.estado, "OPEN")
        self.assertEqual((await circuito.consultar(lenta, 1))["tentativas"], [])


class TestHTTPComUsuarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ambiente = laboratorio()
        ambiente.__enter__()
        cls.addClassCleanup(ambiente.__exit__, None, None, None)

    def test_rede_separada_do_tempo_http(self):
        linhas = []
        resumo = medir_grupo(linhas, "rede", 10, rede_ms=120)
        self.assertEqual(resumo["completas"], 10)
        self.assertEqual({l["cliente"] for l in linhas}, set(range(1, 11)))
        # A comparação é relativa ao próprio pedido, sem exigir CPU ou rede rápidas.
        for linha in linhas:
            self.assertGreaterEqual(linha["total_ms"]-linha["http_ms"], 119)
            self.assertTrue(all(linha[n] == "sucesso" for n in "ABCD"))

    def test_disputa_por_32_litros_e_alternativas(self):
        pedidos = disputar(30, 2)
        self.assertEqual(sum(p["status"] == "reservado" for p in pedidos), 16)
        self.assertEqual(sum(p["alternativas"] == "B" for p in pedidos), 14)
        self.assertEqual(pedidos[-1]["litros_disponiveis"], 0)

    def test_timeout_seguido_de_dez_reenvios(self):
        resumo = reenviar()
        self.assertEqual(resumo["http_inicial"], 503)
        self.assertEqual(resumo["registros"], 1)
        self.assertEqual(resumo["saldo"], 80)
        self.assertEqual(resumo["conflito"], 409)

    def test_limites_da_disputa(self):
        rota = "/api/postos/A/disputa"
        for valores in ([], [1], [1]*31, [0, 1], [1, True]):
            with self.subTest(litros=valores):
                codigo, _ = http(rota, dict(**CONSULTA, litros=valores), "POST")
                self.assertEqual(codigo, 422)

    def test_trinta_pedidos_em_outra_cidade(self):
        dados = dict(cidade="Manaus", combustivel="etanol", litros=[3]*30)
        codigo, r = http("/api/postos/C/disputa", dados, "POST")
        self.assertEqual(codigo, 200)
        self.assertEqual(len(r["pedidos"]), 30)
        self.assertTrue(all(p["status"] == "saldo_insuficiente" for p in r["pedidos"]))
        self.assertTrue(all(p["total"] == 0 for p in r["pedidos"]))
        self.assertEqual(len({p["pedido_id"] for p in r["pedidos"]}), 30)
