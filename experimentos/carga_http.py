"""Rajadas de clientes HTTP e disputa de estoque em um laboratório isolado."""
import csv
import json
import platform
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from statistics import mean, median

from experimentos.trabalho2 import agora, configurar, consultar, http, laboratorio
from scripts.demo_api import ATRASOS

PASTA = Path("resultados/carga")
CONSULTA = {"cidade": "Belém", "combustivel": "gasolina_comum"}
NIVEIS = (1, 10, 25, 50, 100)
ATRASOS_REDE = (100, 300, 800)
RODADAS = 3


def exigir(condicao, mensagem):
    if not condicao:
        raise AssertionError(mensagem)


def simultaneos(usuarios, acao):
    """Libera uma thread por cliente somente após a criação da última."""
    if type(usuarios) is not int or not 1 <= usuarios <= 100:
        raise ValueError("Use de 1 a 100 clientes")
    barreira = threading.Barrier(usuarios, timeout=15)

    def iniciar(cliente):
        barreira.wait()
        return acao(cliente)

    with ThreadPoolExecutor(max_workers=usuarios) as pool:
        return list(pool.map(iniciar, range(1, usuarios + 1)))


def medir_cliente(cenario, usuarios, rodada, cliente, rede_ms):
    # Simula o tempo de ida e volta cliente-agregador fora do timeout dos postos.
    inicio = time.perf_counter()
    if rede_ms:
        time.sleep(rede_ms / 2000)
    r = consultar(5, cenario, rodada, cliente)
    if rede_ms:
        time.sleep(rede_ms / 2000)
    fim = time.perf_counter()
    postos = r["postos"]
    tentativas = [t for p in postos.values() for t in p["tentativas"]]
    linha = dict(
        cenario=cenario, usuarios=usuarios, rede_ms=rede_ms, rodada=rodada, cliente=cliente,
        envio_utc=r["inicio"], http=r["http"], ofertas=r["ofertas"],
        total_ms=round((fim-inicio)*1000, 2), http_ms=r["total"], agregador_ms=r["backend"],
        timeouts=sum(t["status"] == "timeout" for t in tentativas),
        retries=sum(t["evento"] == "retry" for t in tentativas),
        sondagens=sum(t["evento"] == "recuperacao" for t in tentativas),
        bloqueios=sum(not p["tentativas"] for p in postos.values()),
        erro=r.get("erro", ""),
    )
    for nome in "ABCD":
        p = postos.get(nome, {})
        linha[nome] = p.get("status", "")
        linha[nome+"_ms"] = p.get("tempo_ms")
        linha[nome+"_circuito"] = p.get("circuito", "")
    return inicio, fim, linha


def resumir(linhas, segundos):
    tempos = sorted(l["total_ms"] for l in linhas)
    ok = [l for l in linhas if l["http"] == 200]
    return dict(
        consultas=len(linhas),
        completas=sum(l["ofertas"] == 4 for l in ok),
        parciais=sum(0 < l["ofertas"] < 4 for l in ok),
        vazias=sum(l["ofertas"] == 0 for l in ok),
        erros=len(linhas)-len(ok),
        media_ms=round(mean(tempos), 2), mediana_ms=round(median(tempos), 2),
        p95_ms=tempos[ceil(.95*len(tempos))-1], max_ms=max(tempos),
        http_ms=round(mean(l["http_ms"] for l in linhas), 2),
        respostas_s=round(len(ok)/segundos, 2),
        **{chave:sum(l[chave] for l in linhas)
           for chave in ("timeouts", "retries", "bloqueios", "sondagens")},
    )


def normalizar():
    # A medição de um nível novo deve começar com quatro circuitos fechados.
    for tentativa in range(2):
        if tentativa:
            time.sleep(5.2)
        if consultar(0, "controle")["ofertas"] == 4:
            return
    raise RuntimeError("Os quatro postos não se recuperaram no intervalo de controle")


def medir_grupo(registros, cenario, usuarios, rede_ms=0, rodadas=1):
    amostra = []
    segundos = 0
    for rodada in range(1, rodadas + 1):
        lote = simultaneos(usuarios, lambda cliente: medir_cliente(
            cenario, usuarios, rodada, cliente, rede_ms))
        segundos += max(f for _, f, _ in lote) - min(i for i, _, _ in lote)
        linhas = [r for _, _, r in lote]
        amostra.extend(linhas)
        if cenario in ("normal", "rede", "lento") and any(r["ofertas"] < 4 for r in linhas):
            normalizar()
    registros.extend(amostra)
    resumo = dict(cenario=cenario, usuarios=usuarios, rede_ms=rede_ms,
                  rodadas=rodadas, **resumir(amostra, segundos))
    unidade = "cliente" if usuarios == 1 else "clientes"
    print(f"{cenario:12} {usuarios:3} {unidade}, rede {rede_ms:3} ms, "
          f"{resumo['completas']}/{len(amostra)} completas, P95 {resumo['p95_ms']} ms", flush=True)
    return resumo


def reservar(posto, pedido_id, litros):
    inicio = time.perf_counter()
    codigo, recibo = http(f"/api/postos/{posto}/reservas",
                           dict(**CONSULTA, pedido_id=pedido_id, litros=litros), "POST")
    return codigo, recibo, round(1000*(time.perf_counter()-inicio), 2)


def disputar(usuarios=50, litros=2):
    """Cada cliente tem sua conexão, seu pedido e a mesma oferta de 32 L."""
    def comprar(i):
        codigo, r, tempo = reservar("A", f"cliente-{i}", litros)
        exigir(codigo == 200, f"Reserva {i} sem confirmação HTTP ({codigo})")
        return dict(cliente=i, tempo_ms=tempo,
                    alternativas=",".join(p["posto"] for p in r.get("alternativas", [])),
                    **{k:r[k] for k in ("pedido_id", "ordem", "status", "litros",
                                         "litros_disponiveis", "total", "economia")})

    pedidos = sorted(simultaneos(usuarios, comprar), key=lambda r: r["ordem"])
    codigo, historico = http("/api/postos/A/reservas")
    exigir(codigo == 200 and len(historico) == usuarios, "Histórico incorreto em A")
    exigir(len({p["pedido_id"] for p in pedidos}) == usuarios, "IDs repetidos")
    saldo = 32
    for posicao, pedido in enumerate(pedidos, 1):
        aprovado = saldo >= litros
        if aprovado:
            saldo -= litros
        exigir(pedido["ordem"] == posicao and pedido["litros_disponiveis"] == saldo,
               f"Saldo inconsistente no pedido {posicao}")
        exigir(pedido["status"] == ("reservado" if aprovado else "saldo_insuficiente"),
               "Resultado incompatível com o estoque")
        exigir(round(pedido["total"]*100) == (559*litros if aprovado else 0)
               and round(pedido["economia"]*100) == (30*litros if aprovado else 0),
               "Preço ou economia incorretos")
        exigir(pedido["alternativas"] == ("" if aprovado else "B"), "Alternativa inadequada")
    final = consultar(0, "apos_reservas")["postos"]["A"]
    exigir(final["litros_disponiveis"] == saldo and final["preco"] == (5.59 if saldo else 5.89),
           "Preço final ou saldo incorreto")
    return pedidos


def testar_reenvio():
    """Simula uma confirmação perdida sem repetir a baixa de estoque."""
    configurar(1500, posto="B")
    try:
        codigo, _, espera = reservar("B", "confirmacao-lenta", 6)
        exigir(codigo == 503, "Esperava confirmação expirada")
        limite = time.monotonic()+4
        while True:
            status, historico = http("/api/postos/B/reservas")
            if status == 200 and historico:
                break
            exigir(time.monotonic() < limite, "O posto não concluiu o pedido tardio")
            time.sleep(.05)
    finally:
        configurar(ATRASOS["B"], posto="B")
    respostas = simultaneos(10, lambda _: reservar("B", "confirmacao-lenta", 6))
    exigir(all(c == 200 and r == historico[0] for c, r, _ in respostas),
           "Confirmações diferentes para o mesmo pedido")
    conflito = reservar("B", "confirmacao-lenta", 7)[0]
    codigo_final, registros = http("/api/postos/B/reservas")
    saldo = consultar(0, "apos_reenvio")["postos"]["B"]["litros_disponiveis"]
    exigir(conflito == 409 and codigo_final == 200 and len(registros) == 1 and saldo == 80,
           "Reenvio alterou o estoque ou o histórico")
    return dict(http_inicial=codigo, espera_ms=espera, reenvios=len(respostas),
                conflito=conflito, registros=len(registros), saldo=saldo)


def salvar_csv(caminho, linhas):
    with caminho.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]), delimiter=";")
        w.writeheader()
        w.writerows(linhas)


def executar():
    dados = dict(inicio_utc=agora(), python=platform.python_version(),
                 sistema=platform.system(), atrasos_ms=ATRASOS, grupos=[])
    registros = []

    def medir(*args, **kwargs):
        grupo = medir_grupo(registros, *args, **kwargs)
        dados["grupos"].append(grupo)
        return grupo

    with laboratorio():
        normalizar()
        for n in NIVEIS:
            medir("normal", n, rodadas=RODADAS)
        for atraso in ATRASOS_REDE:
            medir("rede", 10, atraso, rodadas=RODADAS)
        configurar(800)
        medir("lento", 10, rodadas=RODADAS)
        configurar(1500)
        configurar(ATRASOS["A"], True, posto="A")
        falha = medir("falha", 10)
        exigir(falha["timeouts"] > 0 and falha["retries"] > 0, "Faltaram timeout e retry")
        exigir(all(l["A"] == "indisponivel" and l["B"] == l["C"] == "sucesso"
                   and l["D"] == "timeout" for l in registros[-10:]), "Falha não isolada")
        bloqueio = medir("bloqueio", 10)
        exigir(bloqueio["bloqueios"] == 20 and bloqueio["parciais"] == 10,
               "Circuitos deveriam proteger A e D")
        for nome in "AD":
            configurar(ATRASOS[nome], posto=nome)
        time.sleep(5.2)
        sondagem = medir("sondagem", 10)
        exigir(sondagem["sondagens"] == 2, "Esperava uma sondagem por posto")
        exigir(medir("recuperado", 10)["completas"] == 10, "Recuperação incompleta")
        pedidos = disputar()
        aprovados = [p for p in pedidos if p["status"] == "reservado"]
        dados["disputa"] = dict(usuarios=len(pedidos), litros=pedidos[0]["litros"],
                                aprovados=len(aprovados), recusados=len(pedidos)-len(aprovados),
                                saldo=pedidos[-1]["litros_disponiveis"],
                                economia=round(sum(p["economia"] for p in aprovados), 2))
        dados["reenvio"] = testar_reenvio()
    dados["fim_utc"] = agora()
    PASTA.mkdir(parents=True, exist_ok=True)
    salvar_csv(PASTA/"consultas.csv", registros)
    salvar_csv(PASTA/"reservas.csv", pedidos)
    (PASTA/"resumo.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf8")
    print(len(registros), "consultas verificadas.", dados["disputa"], dados["reenvio"])


if __name__ == "__main__":
    from experimentos.relatorio_carga import gerar
    executar()
    gerar(PASTA)
