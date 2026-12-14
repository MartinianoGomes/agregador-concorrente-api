"""Gera recortes fictícios e executa uma demonstração local reproduzível."""
import argparse
import asyncio
import csv
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path
from threading import Barrier

from src.api.services.circuito import Circuito
from src.api.services.graficos import barras, graficos
from src.api.services.promocoes import Promocoes, capacidade
from src.posto import carregar_ofertas

PASTA = Path("resultados/demo")
ATRASOS = dict(A=180, B=320, C=240, D=390)


def preparar():
    PASTA.mkdir(parents=True, exist_ok=True)
    postos = {}
    for i, nome in enumerate("ABCD"):
        arquivo = PASTA / f"posto_{nome}.csv"
        postos[nome] = arquivo
        with arquivo.open("w", newline="", encoding="utf8") as f:
            gravar = csv.writer(f, delimiter=";").writerow
            gravar(["Municipio", "Produto", "Valor de Venda", "Data da Coleta",
                    "CNPJ da Revenda", "Revenda", "Nome da Rua", "Numero Rua"])
            for j, cidade in enumerate(["Belém", "Manaus", "Porto Velho", "Macapá", "Palmas",
                                        "Rio Branco", "Boa Vista", "Marabá"]):
                for k, produto in enumerate(["GASOLINA", "GASOLINA ADITIVADA", "ETANOL", "DIESEL S10"]):
                    valor = [589, 619, 409, 607][k]+j*4+[0, 6, 10, 18][(i+j+k)%4]
                    gravar([cidade, produto, valor/100, "14/12/2026", f"000{i}{j}",
                            ["Horizonte", "Tapajós", "Arara", "Vitória"][i],
                            "Avenida Exemplo", 100+i])
    return postos


def supervisionar(agregador, postos):
    """A perda de um posto não encerra os outros processos."""
    monitorados = postos.copy()
    while agregador.poll() is None:
        for nome, posto in list(monitorados.items()):
            if posto.poll() is not None:
                del monitorados[nome]
                print(
                    f"Posto {nome} parou. O agregador continua em execução. "
                    f"Para reativar esse posto, execute em outro terminal "
                    f"python {' '.join(posto.args[1:])}",
                    file=sys.stderr,
                )
        time.sleep(.5)
    if agregador.returncode:
        raise SystemExit(f"O agregador encerrou com código {agregador.returncode}.")


def servir(arquivos):
    import fastapi, httpx, pydantic_settings, uvicorn  # verifica dependências antes dos processos

    postos = {}
    agregador = None
    ambiente = dict(os.environ, MODO_DEMO="true", TIMEOUT_POSTO_S="1")
    try:
        for porta, nome in enumerate(ATRASOS, 6001):
            ambiente[f"POSTO_{nome}_URL"] = f"http://127.0.0.1:{porta}"
            if nome not in arquivos:
                print(f"Posto {nome} sem base configurada.", file=sys.stderr)
                continue
            postos[nome] = subprocess.Popen([
                sys.executable, "-m", "src.api.services.posto_http", "--nome", nome,
                "--porta", str(porta), "--latencia-ms", str(ATRASOS[nome]), "--anp", str(arquivos[nome])
            ])
        agregador = subprocess.Popen([
            sys.executable, "-m", "uvicorn", "src.api.main:app",
            "--host", "127.0.0.1", "--port", "8000"
        ], env=ambiente)
        supervisionar(agregador, postos)
    except KeyboardInterrupt:
        pass
    finally:
        for processo in [agregador, *postos.values()]:
            if processo is None:
                continue
            if processo.poll() is None:
                processo.terminate()
            processo.wait()


def disputa(posto):
    barreira = Barrier(3)

    def comprar(i):
        barreira.wait()
        return posto.reservar(str(i), "Belém", "gasolina_comum", 16)

    with ThreadPoolExecutor(max_workers=3) as pool:
        return sorted(pool.map(comprar, range(3)), key=lambda r: r["ordem"])


async def relatorio(arquivos):
    postos = {n: Promocoes(n, carregar_ofertas(arq), capacidade(n)) for n, arq in arquivos.items()}
    circuitos = {n: Circuito(n, pausa=.1) for n in postos}

    async def consultar(n, atraso):
        async def chamada():
            await asyncio.sleep(atraso/1000)
            return postos[n].consultar("Belém", "gasolina_comum")
        return await circuitos[n].consultar(chamada, .8)

    await asyncio.sleep(.01)  # inicializa o temporizador antes de medir
    dados = {}
    tempos = {}
    for modo in ("sequencial", "concorrente"):
        inicio = time.perf_counter()
        if modo == "sequencial":
            linhas = [await consultar(n, t) for n, t in ATRASOS.items()]
        else:
            linhas = await asyncio.gather(*(consultar(n, t) for n, t in ATRASOS.items()))
        tempos[modo] = round(1000*(time.perf_counter()-inicio), 2)
        dados[modo] = sorted(linhas, key=lambda r: r.get("preco", float("inf")))
    dados["tempos_ms"] = tempos
    dados["parcial"] = await asyncio.gather(*(
        consultar(n, 1100 if n == "D" else t) for n, t in ATRASOS.items()
    ))
    dados["bloqueado"] = await consultar("D", 0)
    await asyncio.sleep(.12)
    dados["antes_do_teste"] = circuitos["D"].estado
    dados["recuperado"] = await consultar("D", 10)
    pedidos = dados["pedidos"] = disputa(postos["A"])
    figuras = graficos([r for r in linhas if r["status"] == "sucesso"], tempos)
    figuras["pedidos"] = barras("Posto A · saldo após cada pedido (L)",
                                {str(p["ordem"]): p["litros_disponiveis"] for p in pedidos})
    bruto = json.dumps(dados, ensure_ascii=False, indent=2)
    (PASTA/"resultados.json").write_text(bruto, encoding="utf8")
    html = """<!doctype html><html lang="pt-BR"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Abastece Norte · Experimento local</title>
    <style>body{max-width:1050px;margin:4% auto;padding:16px;font:16px/1.6 Segoe UI,sans-serif;
    color:#143739;background:#f3f7f6}section{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr))}
    svg,article,details{background:white;border-radius:18px;padding:18px;box-sizing:border-box;width:100%}
    article,details{margin-top:16px}pre{overflow:auto}summary{cursor:pointer}</style>
    <h1>Abastece Norte</h1><p>Belém · Gasolina comum · Dados fictícios · Execução local sem rede</p>
    <section>""" + "".join(figuras.values()) + "</section>"
    html += "<article><b>Postos antes das reservas</b>"
    for r in dados["concorrente"]:
        if r["status"] == "sucesso":
            html += (f'<p>{r["posto"]} · {escape(r["nome"])} · {escape(r["endereco"])}'
                     f' · R$ {r["preco"]:.2f}/L · {r["litros_disponiveis"]} L · {r["tempo_ms"]} ms</p>')
    html += "</article>"
    html += "<article><b>Três pedidos simultâneos de 16 L para 32 L</b>"
    for r in pedidos:
        html += f'<p>Pedido {r["ordem"]} · {r["status"].replace("_"," ")} · saldo de {r["litros_disponiveis"]} L</p>'
    html += "<b>Consulta com atraso no posto D</b><p>"
    html += " · ".join(f'{r["posto"]} ({r["status"]})' for r in dados["parcial"])
    html += f'</p>Circuito D · {dados["bloqueado"]["circuito"]} → {dados["antes_do_teste"]} → {dados["recuperado"]["circuito"]}</article>'
    html += f"<details><summary>Ver resultados completos</summary><pre>{escape(bruto)}</pre></details></html>"
    (PASTA/"relatorio.html").write_text(html, encoding="utf8")
    print(tempos, PASTA/"relatorio.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--servir", action="store_true")
    args = parser.parse_args()
    arquivos = preparar()
    if args.servir:
        servir(arquivos)
    else:
        asyncio.run(relatorio(arquivos))
