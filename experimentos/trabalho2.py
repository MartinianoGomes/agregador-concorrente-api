"""Executa os seis cenários HTTP sem usar os processos da demonstração."""
import asyncio
import csv
import json
import multiprocessing as mp
import os
import socket
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from scripts import demo_api, web_local

SAIDA = Path("resultados/trabalho2")
PORTAS = dict(zip("ABCD", range(6201, 6205)))
API = 8200


def agora():
    return datetime.now(timezone.utc).isoformat()


def atender(pasta):
    os.chdir(pasta)
    web_local.PORTAS.update(PORTAS)
    web_local.ativar_registro()
    loop = web_local.loop_agregador()
    backend = web_local.Agregador()

    def responder(*args):
        return asyncio.run_coroutine_threadsafe(backend.atender(*args), loop).result()

    threading.Thread(target=loop.run_forever, daemon=True).start()
    web_local.servidor(API, responder, silencioso=True).serve_forever()


def http(rota, dados=None, metodo="GET", porta=API):
    conn = HTTPConnection("127.0.0.1", porta, timeout=15)
    try:
        conn.request(metodo, rota, json.dumps(dados) if dados else None,
                     {"Content-Type": "application/json"})
        resposta = conn.getresponse()
        return resposta.status, json.loads(resposta.read())
    finally:
        conn.close()


def iniciar(alvo, args, porta):
    processo = mp.get_context("spawn").Process(target=alvo, args=args)
    processo.start()
    try:
        for _ in range(80):
            if not processo.is_alive():
                break
            try:
                if http("/health", porta=porta)[0] == 200:
                    return processo
            except OSError:
                time.sleep(.05)
        raise RuntimeError(f"Não foi possível iniciar na porta {porta}")
    except BaseException:
        parar(processo)
        raise


def parar(p):
    if p.is_alive():
        p.terminate()
    p.join()


def configurar(atraso, desligado=False, posto="D"):
    codigo, _ = http(f"/api/postos/{posto}/controle",
                     dict(latencia_ms=atraso, indisponivel=desligado), "PUT")
    if codigo != 200:
        raise RuntimeError(f"Falha ao configurar o posto {posto} (HTTP {codigo})")


def consultar(exp, fase, rodada=1, cliente=1, barreira=None):
    if barreira:
        barreira.wait(timeout=10)
    inicio = time.perf_counter()
    r = dict(exp=exp, fase=fase, rodada=rodada, cliente=cliente, inicio=agora(),
             http=0, ofertas=0, backend=None, postos={})
    try:
        modo = "sequencial" if fase == "sequencial" else "concorrente"
        codigo, d = http("/api/consultas/combinar", dict(
            cidade="Belém", combustivel="gasolina_comum", estrategia=modo), "POST")
        r["http"] = codigo
        if codigo == 200:
            r.update(ofertas=len(d["resultados"]), backend=d["tempo_ms"],
                     postos={p["posto"]:p for p in d["resultados"]+d["indisponiveis"]})
    except (OSError, HTTPException, ValueError) as exc:
        r["http"] = 0
        r["erro"] = str(exc)
    r.update(fim=agora(), total=round((time.perf_counter()-inicio)*1000, 2))
    return r


def medir(pasta, processos, arquivos):
    dados = dict(inicio=agora(), pids={n:p.pid for n,p in processos.items()}, consultas=[])
    linhas = dados["consultas"]

    def medir_um(exp, fase, rodada=1):
        r = consultar(exp, fase, rodada)
        linhas.append(r)
        return r

    assert consultar(0, "aquecimento")["ofertas"] == 4
    for i in range(1, 4):
        for modo in ("sequencial", "concorrente"):
            assert medir_um(1, modo, i)["ofertas"] == 4
    for atraso in (0, 200, 390, 600, 850):
        configurar(atraso)
        for i in range(1, 4):
            medir_um(2, str(atraso), i)

    configurar(700)
    with ThreadPoolExecutor(1) as pool:
        tarefa = pool.submit(consultar, 3, "interrupção")
        time.sleep(.2)
        configurar(700, True)
        dados["desligamento"] = agora()
        r = tarefa.result()
        linhas.append(r)
        d = r["postos"]["D"]
        assert d["tentativas"][0]["inicio_utc"] < dados["desligamento"] < r["fim"]
        assert r["ofertas"] == 3 and d["status"] == "indisponivel"
    configurar(390)
    time.sleep(5.2)
    assert medir_um(3, "retorno")["ofertas"] == 4

    configurar(1500)
    for fase in ("timeout", "bloqueio", "sondagem falha", "novo bloqueio", "recuperação"):
        if fase in ("sondagem falha", "recuperação"):
            time.sleep(5.2)
        if fase == "recuperação":
            configurar(390)
        medir_um(4, fase)
    assert [len(r["postos"]["D"]["tentativas"]) for r in linhas if r["exp"] == 4] == [2,0,1,0,1]
    assert linhas[-1]["ofertas"] == 4

    for n in (1, 4, 8, 12):
        for i in range(1, 4):
            barreira = threading.Barrier(n)
            with ThreadPoolExecutor(n) as pool:
                lote = [pool.submit(consultar, 5, str(n), i, j+1, barreira) for j in range(n)]
                linhas.extend(t.result() for t in lote)
            if any(r["ofertas"] < 4 for r in linhas[-n:]):
                time.sleep(5.2)
                medir_um(5, "normalização", i)

    medir_um(6, "antes")
    parar(processos["D"])
    assert medir_um(6, "processo parado")["ofertas"] == 3
    processos["D"] = iniciar(web_local.posto, ("D", arquivos["D"], PORTAS["D"], True), PORTAS["D"])
    dados["reinicio"] = agora()
    time.sleep(5.2)
    assert medir_um(6, "sondagem")["ofertas"] == 4
    assert medir_um(6, "estável")["ofertas"] == 4
    dados["pids_finais"] = {n:p.pid for n,p in processos.items()}
    dados["fim"] = agora()
    return dados


@contextmanager
def laboratorio():
    """Usa bases e serviços descartáveis e nunca controla a demonstração em uso."""
    for porta in [API, *PORTAS.values()]:
        with socket.socket() as teste:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                teste.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                teste.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                teste.bind(("127.0.0.1", porta))
            except OSError as exc:
                raise RuntimeError(f"Porta de teste {porta} indisponível") from exc
    with tempfile.TemporaryDirectory() as temp:
        pasta = Path(temp)
        anterior = demo_api.PASTA
        try:
            demo_api.PASTA = pasta
            arquivos = demo_api.preparar()
        finally:
            demo_api.PASTA = anterior
        processos = {}
        try:
            for n, porta in PORTAS.items():
                processos[n] = iniciar(web_local.posto, (n, arquivos[n], porta, True), porta)
            processos["api"] = iniciar(atender, (pasta,), API)
            yield pasta, processos, arquivos
        finally:
            for p in processos.values():
                parar(p)


def executar():
    SAIDA.mkdir(parents=True, exist_ok=True)
    with laboratorio() as (pasta, processos, arquivos):
        dados = medir(pasta, processos, arquivos)
        logs = (pasta/"logs/consultas.jsonl").read_text(encoding="utf8").splitlines()
        inicio_medicoes = dados["consultas"][0]["inicio"]
        eventos = [e for e in map(json.loads, logs) if e["inicio_utc"] >= inicio_medicoes]
        assert any(e["inicio_utc"] == next(r for r in dados["consultas"] if r["exp"] == 3)["postos"]["D"]["tentativas"][0]["inicio_utc"]
                   and e["status"] == "indisponivel" for e in eventos)
        (SAIDA/"eventos.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False)+"\n" for e in eventos), encoding="utf8")
    (SAIDA/"medicoes.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf8")
    with (SAIDA/"consultas.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        campos = ["exp","fase","rodada","cliente","inicio","http","ofertas","total","backend"]
        w.writerow(campos+["A_ms","B_ms","C_ms","D_ms"])
        for r in dados["consultas"]:
            w.writerow([r[k] for k in campos]+[r["postos"].get(n,{}).get("tempo_ms") for n in PORTAS])
    print(len(dados["consultas"]), "consultas medidas em", SAIDA)


if __name__ == "__main__":
    from experimentos.relatorio_web import gerar
    executar()
    gerar()
