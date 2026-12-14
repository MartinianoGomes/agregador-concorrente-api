"""Regressões do laboratório HTTP e da supervisão de processos da demonstração."""
import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import Mock, patch

from scripts import demo_api, web_local


class TestSupervisao(unittest.TestCase):
    def test_queda_do_posto_nao_encerra_o_agregador(self):
        api = Mock(returncode=0)
        api.poll.side_effect = [None, None, 0]
        a = Mock(args=["python", "-m", "src.api.services.posto_http", "--nome", "A"])
        a.poll.return_value = 1
        b = Mock()
        b.poll.return_value = None
        saida = io.StringIO()
        with patch.object(demo_api.time, "sleep"), redirect_stderr(saida):
            demo_api.supervisionar(api, {"A": a, "B": b})
        self.assertEqual(api.poll.call_count, 3)
        self.assertEqual(b.poll.call_count, 2)
        self.assertEqual(saida.getvalue().count("Posto A parou"), 1)
        api.terminate.assert_not_called()
        b.terminate.assert_not_called()


class TestOfertasParciais(unittest.IsolatedAsyncioTestCase):
    consulta = {"cidade": "Belém", "combustivel": "gasolina_comum"}

    @staticmethod
    def responder(nome, metodo, caminho, dados):
        if nome == "A":
            raise ConnectionRefusedError("Posto A fora do ar")
        preco = {"B": 5.95, "C": 5.99, "D": 6.07}[nome]
        return 200, dict(posto=nome, status="sucesso", preco=preco, litros_disponiveis=20)

    async def test_queda_do_mais_barato_e_recuperacao(self):
        api = web_local.Agregador()
        with patch.object(web_local, "enviar", side_effect=self.responder):
            codigo, r = await api.atender("POST", "/api/consultas/combinar", self.consulta)
            self.assertEqual(codigo, 200)
            self.assertEqual([p["posto"] for p in r["resultados"]], ["B", "C", "D"])
            self.assertEqual(r["menor_preco"], {"posto": "B", "preco": 5.95})
            falha, = r["indisponiveis"]
            self.assertEqual(falha["posto"], "A")
            self.assertEqual(falha["circuito"], "OPEN")
            self.assertEqual(len(falha["tentativas"]), 2)
            outra = await api.consultar(self.consulta, "sequencial")
            self.assertEqual(outra["indisponiveis"][0]["tentativas"], [])
            self.assertEqual(outra["resultados"][0]["posto"], "B")

        def restaurado(nome, *args):
            if nome == "A":
                return 200, dict(posto="A", status="sucesso", preco=5.89, litros_disponiveis=32)
            return self.responder(nome, *args)

        api.circuitos["A"].ate -= 6
        with patch.object(web_local, "enviar", side_effect=restaurado):
            r = await api.consultar(self.consulta, "concorrente")
        self.assertEqual(r["indisponiveis"], [])
        self.assertEqual(r["menor_preco"]["posto"], "A")
        self.assertEqual(r["resultados"][0]["tentativas"][0]["evento"], "recuperacao")
        self.assertEqual(r["resultados"][0]["circuito"], "CLOSED")

    async def test_sem_cobertura_nao_gera_retry(self):
        def cobertura(nome, *args):
            if nome == "A":
                return 200, dict(posto="A", status="nao_atendida")
            return self.responder(nome, *args)

        with patch.object(web_local, "enviar", side_effect=cobertura):
            r = await web_local.Agregador().consultar(self.consulta, "concorrente")
        self.assertEqual(len(r["resultados"]), 3)
        falha, = r["indisponiveis"]
        self.assertEqual(falha["status"], "nao_atendida")
        self.assertEqual(falha["circuito"], "CLOSED")
        self.assertEqual(len(falha["tentativas"]), 1)

    async def test_nenhum_posto_disponivel(self):
        with patch.object(web_local, "enviar", return_value=(503, {})):
            codigo, r = await web_local.Agregador().atender("POST", "/api/consultas/combinar", self.consulta)
        self.assertEqual(codigo, 200)
        self.assertEqual(r["resultados"], [])
        self.assertIsNone(r["menor_preco"])
        self.assertEqual({p["posto"] for p in r["indisponiveis"]}, set("ABCD"))
