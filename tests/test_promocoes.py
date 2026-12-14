import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from src.api.services.promocoes import Promocoes
from src.api.services.circuito import Circuito
from src.api.services.graficos import barras
from src.posto import carregar_base_precos, carregar_ofertas


class EstoqueTest(unittest.TestCase):
    def setUp(self):
        self.posto = Promocoes("A", {("belem", "etanol"): {"preco": 4.09}}, 32)

    def test_disputa(self):
        def comprar(i):
            return self.posto.reservar(str(i), "Belém", "etanol", 16)
        with ThreadPoolExecutor(max_workers=10) as pool:
            respostas = list(pool.map(comprar, range(50)))
        self.assertEqual(sum(r["status"] == "reservado" for r in respostas), 2)
        self.assertEqual(self.posto.consultar("BELEM", "etanol")["litros_disponiveis"], 0)
        self.assertTrue(all(r["total"] == 0 for r in respostas if r["status"] != "reservado"))

    def test_idempotencia(self):
        def repetir(_):
            return self.posto.reservar("abc", "Belém", "etanol", 5)
        with ThreadPoolExecutor(max_workers=10) as pool:
            respostas = list(pool.map(repetir, range(20)))
        self.assertEqual(len(self.posto.historico()), 1)
        self.assertTrue(all(r["litros_disponiveis"] == 27 for r in respostas))
        with self.assertRaises(ValueError):
            self.posto.reservar("abc", "Belém", "etanol", 7)

    def test_recusa_integral(self):
        for qtd in [0, -1, 1.5, True]:
            with self.assertRaises(ValueError):
                self.posto.reservar("a", "Belém", "etanol", qtd)
        recibo = self.posto.reservar("a", "Belém", "etanol", 33)
        self.assertEqual(recibo["litros_disponiveis"], 32)

    def test_preco_vigente_e_ultimo_recibo(self):
        dados = {("belem", "gasolina_comum"): {"preco": 5.89},
                 ("manaus", "gasolina_comum"): {"preco": 5.93},
                 ("belem", "etanol"): {"preco": 4.09}}
        a = Promocoes("A", dados, 32)
        inicial = a.consultar("Belém", "gasolina_comum")
        self.assertEqual((inicial["preco_normal"], inicial["preco"]), (5.89, 5.59))
        self.assertEqual(inicial["desconto_por_litro"], 0.30)

        def comprar(i):
            return a.reservar(str(i), "Belém", "gasolina_comum", 16)

        with ThreadPoolExecutor(max_workers=3) as pool:
            pedidos = sorted(pool.map(comprar, range(3)), key=lambda p: p["ordem"])
        self.assertEqual([p["total"] for p in pedidos], [89.44, 89.44, 0])
        self.assertEqual([p["economia"] for p in pedidos], [4.8, 4.8, 0])
        self.assertEqual([p["litros_disponiveis"] for p in pedidos], [16, 0, 0])
        self.assertEqual(pedidos[1], comprar(pedidos[1]["pedido_id"]))
        final = a.consultar("BELEM", "gasolina_comum")
        self.assertFalse(final["promocao_ativa"])
        self.assertEqual(final["preco"], 5.89)
        self.assertEqual(final["desconto_por_litro"], 0)
        self.assertEqual(a.consultar("Manaus", "gasolina_comum")["preco"], 5.63)
        self.assertTrue(a.consultar("Belém", "etanol")["promocao_ativa"])

    def test_lotes_concluidos_sao_apenas_informativos(self):
        for nome, normal in [("C", 5.99), ("D", 6.07)]:
            with self.subTest(posto=nome):
                posto = Promocoes(nome, {("belem", "gasolina_comum"): {"preco": normal}}, 100)
                oferta = posto.consultar("Belém", "gasolina_comum")
                self.assertEqual(oferta["status"], "sucesso")
                self.assertEqual(oferta["preco"], normal)
                self.assertEqual(oferta["preco_normal"], normal)
                self.assertEqual(oferta["litros_disponiveis"], 0)
                self.assertFalse(oferta["promocao_ativa"])
                recibo = posto.reservar("abc", "Belém", "gasolina_comum", 1)
                self.assertEqual(recibo["status"], "saldo_insuficiente")
                self.assertEqual(recibo["total"], 0)

    def test_pedido_grande_nao_encerra_promocao(self):
        b = Promocoes("B", {("belem", "gasolina_comum"): {"preco": 5.95}}, 86)
        b.reservar("1", "Belém", "gasolina_comum", 87)
        oferta = b.consultar("Belém", "gasolina_comum")
        self.assertTrue(oferta["promocao_ativa"])
        self.assertEqual(oferta["litros_disponiveis"], 86)
        self.assertEqual(oferta["preco"], 5.75)
        self.assertEqual(b.reservar("2", "Belém", "gasolina_comum", 86)["total"], 494.50)
        self.assertEqual(b.consultar("Belém", "gasolina_comum")["preco"], 5.95)

    def test_grafico(self):
        svg = barras("A & B", {"<a>": 0, "b": 0})
        ElementTree.fromstring(svg)
        self.assertNotIn("<a>", svg)

    def test_coleta(self):
        with TemporaryDirectory() as pasta:
            arq = Path(pasta)/"x.csv"
            arq.write_text(
                "Municipio;Produto;Valor de Venda;Data da Coleta;CNPJ da Revenda;Revenda;Nome da Rua\n"
                "BELÉM;GASOLINA;5,10;01/02/2026;1;Antigo;Rua A\n"
                "BELÉM;GASOLINA;6,40;02/02/2026;1;Novo;Rua A\n"
                "BELÉM;GASOLINA;5,90;03/02/2026;2;Sol;Rua B\n", encoding="utf8")
            chave = ("belem", "gasolina_comum")
            self.assertEqual(carregar_base_precos(arq)[chave], 5.9)
            self.assertEqual(carregar_ofertas(arq)[chave], dict(
                preco=5.9, data_coleta="2026-02-03", nome="Sol", endereco="Rua B"))


class CircuitoTest(unittest.IsolatedAsyncioTestCase):
    async def test_falha_e_recuperacao(self):
        c = Circuito("A")

        async def lento():
            await asyncio.sleep(1)

        async def ok():
            await asyncio.sleep(.01)
            return dict(posto="A", status="sucesso")

        resposta = await c.consultar(lento, .01)
        self.assertEqual(resposta["status"], "timeout")
        self.assertEqual(len(resposta["tentativas"]), 2)
        self.assertEqual(c.estado, "OPEN")
        self.assertEqual((await c.consultar(ok, 1))["tentativas"], [])
        c.ate -= 6
        self.assertEqual(c.estado, "HALF-OPEN")
        resultados = await asyncio.gather(c.consultar(ok, 1), c.consultar(ok, 1))
        self.assertEqual(sum(len(r["tentativas"]) for r in resultados), 1)
        self.assertEqual(c.estado, "CLOSED")

    async def test_sem_cobertura_nao_abre_circuito(self):
        async def ausente():
            return dict(status="nao_atendida", posto="A")
        r = await Circuito("A").consultar(ausente, 1)
        self.assertEqual(len(r["tentativas"]), 1)
        self.assertEqual(r["circuito"], "CLOSED")

    async def test_retry_recupera_falha_transitoria(self):
        estados = iter(["indisponivel", "sucesso"])

        async def chamada():
            return dict(posto="A", status=next(estados))

        r = await Circuito("A").consultar(chamada, 1)
        self.assertEqual(r["circuito"], "CLOSED")
        self.assertEqual([t["evento"] for t in r["tentativas"]], ["consulta", "retry"])
        self.assertGreaterEqual(r["tempo_ms"], 95)

    async def test_erro_permanente_nao_repete(self):
        async def invalida():
            return dict(posto="A", status="erro", mensagem="HTTP 422")

        r = await Circuito("A").consultar(invalida, 1)
        self.assertEqual(len(r["tentativas"]), 1)
        self.assertEqual(r["circuito"], "CLOSED")
