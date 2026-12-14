"""Laboratório REST em loopback usando apenas a biblioteca padrão."""
import argparse
import asyncio
import json
import logging
import multiprocessing as mp
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from scripts.demo_api import preparar, ATRASOS
from src.api.services.circuito import Circuito, ativar_registro
from src.api.services.promocoes import Promocoes, capacidade
from src.api.services.graficos import graficos, barras
from src.posto import carregar_ofertas
from src.protocolo import COMBUSTIVEIS


class ServidorLocal(ThreadingHTTPServer):
    # Absorve as conexões simultâneas dos clientes enquanto o servidor as aceita.
    request_queue_size = 128


def loop_agregador():
    loop = asyncio.new_event_loop()
    # As chamadas HTTP bloqueantes disputam o mesmo executor de asyncio.to_thread.
    # Este limite permite até 20 consultas a quatro postos em paralelo.
    loop.set_default_executor(ThreadPoolExecutor(max_workers=80, thread_name_prefix="posto"))
    return loop


def servidor(porta, responder, silencioso=False):
    class Handler(BaseHTTPRequestHandler):
        def log_request(self, code="-", size="-"):
            # Os experimentos em lote já registram as tentativas em JSONL.
            if not silencioso:
                super().log_request(code, size)

        def atender(self):
            try:
                url = urlsplit(self.path)
                n = int(self.headers.get("Content-Length", 0))
                if n < 0 or n > 16384:
                    raise ValueError
                dados = json.loads(self.rfile.read(n)) if n else {
                    k: v[0] for k, v in parse_qs(url.query).items()
                }
                if not isinstance(dados, dict):
                    raise ValueError
                status, corpo = responder(self.command, url.path, dados)
            except (ValueError, KeyError, TypeError):
                status, corpo = 422, {"detail": "Parâmetros inválidos"}
            except Exception:
                logging.exception("Falha na requisição")
                status, corpo = 503, {"detail": "Serviço indisponível"}
            conteudo = json.dumps(corpo, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(conteudo)))
            try:
                self.end_headers()
                self.wfile.write(conteudo)
            except OSError:
                pass

        do_GET = do_POST = do_PUT = atender

    return ServidorLocal(("127.0.0.1", porta), Handler)


def validar(d):
    if not isinstance(d.get("cidade"), str) or not d["cidade"].strip() or d.get("combustivel") not in COMBUSTIVEIS:
        raise ValueError
    return d["cidade"], d["combustivel"]


def posto(nome, arquivo, porta, silencioso=False):
    estoque = Promocoes(nome, carregar_ofertas(arquivo), capacidade(nome))
    controle = False, ATRASOS[nome], 0

    def fora():
        falha, _, ate = controle
        return falha and (not ate or time.monotonic() < ate)

    def responder(metodo, rota, d):
        nonlocal controle
        if metodo == "PUT" and rota == "/admin/controle":
            falha, atraso = d.get("indisponivel", False), d.get("latencia_ms", 0)
            if type(falha) is not bool or type(atraso) is not int or not 0 <= atraso <= 30000:
                raise ValueError
            duracao = d.get("duracao_s", 0)
            if type(duracao) is not int or not 0 <= duracao <= 300:
                raise ValueError
            controle = falha, atraso, time.monotonic()+duracao if duracao else 0
            return 200, d
        if rota == "/health":
            return 200, {"status": "ok", "posto": nome}
        if rota == "/api/reservas" and metodo == "GET":
            return (503, {}) if fora() else (200, estoque.historico())
        cidade, combustivel = validar(d)
        time.sleep(controle[1]/1000)
        if rota == "/api/consulta" and metodo in ("GET", "POST"):
            if fora():
                return 200, dict(posto=nome, status="indisponivel")
            return 200, estoque.consultar(cidade, combustivel)
        if rota == "/api/reservas" and metodo == "POST":
            if fora():
                return 503, {"detail": "Posto indisponível"}
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", d["pedido_id"]) or not 0 < d["litros"] <= 10000 or type(d["litros"]) is not int:
                raise ValueError
            try:
                return 200, estoque.reservar(d["pedido_id"], cidade, combustivel, d["litros"])
            except LookupError:
                return 404, {"detail": "Oferta inexistente"}
            except ValueError as erro:
                return 409, {"detail": str(erro)}
        return 404, {}

    servidor(porta, responder, silencioso).serve_forever()


PORTAS = dict(zip("ABCD", range(6001, 6005)))


def enviar(nome, metodo, caminho, dados):
    conexao = HTTPConnection("127.0.0.1", PORTAS[nome], timeout=1.1)
    try:
        conexao.request(metodo, caminho, json.dumps(dados), {"Content-Type": "application/json"})
        resposta = conexao.getresponse()
        return resposta.status, json.loads(resposta.read())
    except (OSError, ValueError):
        return 503, {"detail": "Sem confirmação do posto"}
    finally:
        conexao.close()


class Agregador:
    def __init__(self):
        self.circuitos = {n: Circuito(n) for n in PORTAS}

    async def consultar(self, d, modo):
        cidade, combustivel = validar(d)
        if modo not in ("sequencial", "concorrente"):
            raise ValueError
        consulta = dict(cidade=cidade, combustivel=combustivel, estrategia=modo)

        async def buscar(n):
            async def chamada():
                codigo, r = await asyncio.to_thread(enviar, n, "POST", "/api/consulta", consulta)
                if codigo != 200:
                    status = "indisponivel" if codigo >= 500 or codigo in (408, 429) else "erro"
                    return dict(posto=n, status=status, mensagem=f"HTTP {codigo}")
                if not isinstance(r, dict) or r.get("posto") != n or (
                    r.get("status") == "sucesso" and type(r.get("preco")) not in (float, int)
                ):
                    raise ValueError("Resposta inconsistente")
                return r
            return await self.circuitos[n].consultar(chamada, 1)

        inicio = time.perf_counter()
        if modo == "sequencial":
            linhas = [await buscar(n) for n in PORTAS]
        else:
            linhas = await asyncio.gather(*(buscar(n) for n in PORTAS))
        ms = round(1000*(time.perf_counter()-inicio), 2)
        ranking = sorted((r for r in linhas if r["status"] == "sucesso"), key=lambda r: r["preco"])
        falhas = [r for r in linhas if r["status"] != "sucesso"]
        menor = {k: ranking[0][k] for k in ("posto", "preco")} if ranking else None
        return dict(consulta=consulta, resultados=ranking, indisponiveis=falhas, tempo_ms=ms,
                    menor_preco=menor, graficos=graficos(ranking, {r["posto"]: r["tempo_ms"] for r in linhas}))

    async def atender(self, metodo, rota, d):
        if rota == "/health":
            return 200, {"status": "ok"}
        if rota == "/api/consultas/combinar" and metodo in ("GET", "POST"):
            return 200, await self.consultar(d, d.get("estrategia", "concorrente"))
        if rota == "/api/consultas/comparar" and metodo == "POST":
            rs = {m: await self.consultar(d, m) for m in ("sequencial", "concorrente")}
            return 200, dict(resultados=rs, grafico=barras("Duração (ms)", {m:r["tempo_ms"] for m,r in rs.items()}))
        match = re.fullmatch("/api/postos/([ABCD])/(controle|reservas|disputa)", rota)
        if not match:
            return 404, {}
        nome, acao = match.groups()
        if acao == "controle" and metodo == "PUT":
            return await asyncio.to_thread(enviar, nome, metodo, "/admin/controle", d)
        if acao == "reservas" and metodo in ("POST", "GET"):
            codigo, r = await asyncio.to_thread(enviar, nome, metodo, "/api/reservas", d)
            if metodo == "POST" and codigo == 200 and r["status"] == "saldo_insuficiente":
                ofertas = await self.consultar(d, "concorrente")
                r["alternativas"] = [
                    p for p in ofertas["resultados"]
                    if p["posto"] != nome and p.get("promocao_ativa")
                    and p["litros_disponiveis"] >= d["litros"]
                ]
            return codigo, r
        if acao == "disputa" and metodo == "POST":
            validar(d)
            quantidades = d["litros"]
            if not isinstance(quantidades, list) or not 2 <= len(quantidades) <= 30 or not all(
                type(q) is int and 0 < q <= 10000 for q in quantidades
            ):
                raise ValueError

            async def comprar(q):
                pedido = dict(d, litros=q, pedido_id=uuid4().hex)
                codigo, r = await asyncio.to_thread(enviar, nome, "POST", "/api/reservas", pedido)
                return r if codigo == 200 else dict(pedido, status="sem_confirmacao")

            pedidos = await asyncio.gather(*(comprar(q) for q in quantidades))
            pedidos.sort(key=lambda r:r.get("ordem", float("inf")))
            return 200, dict(pedidos=pedidos, grafico=barras("Saldo (L)", {
                str(r["ordem"]):r["litros_disponiveis"] for r in pedidos if "ordem" in r}))
        return 405, {}


def main():
    logging.basicConfig(level=logging.INFO)
    ativar_registro()
    loop = loop_agregador()
    agregador = Agregador()

    def responder(*args):
        return asyncio.run_coroutine_threadsafe(agregador.atender(*args), loop).result()

    parser = argparse.ArgumentParser()
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument("--primeiro-posto", type=int, default=6001)
    args = parser.parse_args()
    PORTAS.update({n: args.primeiro_posto+i for i,n in enumerate("ABCD")})
    api = servidor(args.porta, responder)
    filhos = []
    try:
        for nome, arquivo in preparar().items():
            p = mp.Process(target=posto, args=(nome, arquivo, PORTAS[nome]))
            p.start()
            filhos.append(p)
        threading.Thread(target=loop.run_forever, daemon=True).start()
        api.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        api.server_close()
        for p in filhos:
            p.terminate()
            p.join()


if __name__ == "__main__":
    main()
