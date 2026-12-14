"""Experimento 5 (REST) — múltiplas requisições simultâneas.

1, 5, 10, 20 e 50 clientes em paralelo, cada um fazendo 5 consultas, nas duas
estratégias, com 200 ms de atraso em todos os postos.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from experimentos import _comum as c
from experimentos.rest import _saida as s
from experimentos.rest._ambiente import AmbienteRest
from src import protocolo as p

NOME = "exp_5_simultaneas"
TITULO = "Experimento 5 — Múltiplas requisições simultâneas (REST)"
ESTRATEGIAS = (p.ESTRATEGIA_SEQUENCIAL, p.ESTRATEGIA_CONCORRENTE)
LATENCIA_BASE_MS = 200


def resumir_clientes(tempos: list[float], duracao_s: float, falhas: int) -> dict:
    est = c.estatisticas(tempos)
    return {
        **est,
        "falhas": falhas,
        "vazao_rps": round(len(tempos) / duracao_s, 2) if duracao_s > 0 and tempos else 0.0,
        "duracao_s": round(duracao_s, 2),
    }


def _cliente(http: httpx.Client, base: str, args, est: str, consultas: int) -> tuple[list[float], int]:
    tempos, falhas = [], 0
    for _ in range(consultas):
        t0 = time.perf_counter()
        try:
            r = http.get(
                f"{base}/api/consultas/combinar",
                params={"cidade": args.cidade, "combustivel": args.combustivel, "estrategia": est},
            )
            r.raise_for_status()
            tempos.append((time.perf_counter() - t0) * 1000)
        except httpx.HTTPError:
            falhas += 1
    return tempos, falhas


def executar(args) -> dict:
    clientes = [1, 5, 10] if args.rapido else [1, 5, 10, 20, 50]
    consultas = 2 if args.rapido else 5
    dados: dict = {e: {} for e in ESTRATEGIAS}
    with AmbienteRest(latencia_ms=LATENCIA_BASE_MS, tag=NOME) as amb:
        config = amb.config()
        for e in ESTRATEGIAS:
            amb.consultar(args.cidade, args.combustivel, e)  # aquecimento
            for n in clientes:
                # os clientes são criados antes de medir (criar httpx.Client é caro e não faz parte do teste)
                https = [httpx.Client(timeout=60.0) for _ in range(n)]
                t0 = time.perf_counter()
                with ThreadPoolExecutor(max_workers=n) as pool:
                    partes = list(pool.map(lambda h: _cliente(h, amb.base, args, e, consultas), https))
                dur = time.perf_counter() - t0
                for h in https:
                    h.close()
                tempos = [t for ts, _ in partes for t in ts]
                dados[e][str(n)] = {
                    **resumir_clientes(tempos, dur, sum(f for _, f in partes)),
                    "tempos_ms": [round(t, 1) for t in tempos],
                }

    cab = ["Clientes", "Estratégia", "Consultas", "Médio (ms)", "p95 (ms)", "Vazão (cons/s)", "Falhas"]
    linhas = [
        [n, c.ROTULO[e], dados[e][str(n)]["n"], dados[e][str(n)]["media"], dados[e][str(n)]["p95"], dados[e][str(n)]["vazao_rps"], dados[e][str(n)]["falhas"]]
        for n in clientes
        for e in ESTRATEGIAS
    ]
    print(c.tabela(cab, linhas))

    nome = s.nome_saida(NOME, args.rapido)
    plt = c.pyplot()
    fig, axs = plt.subplots(1, 3, figsize=(14, 4))
    for ax, chave, rot in zip(axs, ("media", "p95", "vazao_rps"), ("Tempo médio (ms)", "p95 (ms)", "Vazão (consultas/s)")):
        for e in ESTRATEGIAS:
            ax.plot(clientes, [dados[e][str(n)][chave] for n in clientes], marker="o", label=c.ROTULO[e], color=c.COR[e])
        ax.set_xlabel("Clientes simultâneos")
        ax.set_ylabel(rot)
    axs[0].legend()
    s.salvar_fig_rest(fig, f"{nome}_clientes")

    s.salvar_tabela_md(nome, TITULO, cab, linhas)
    s.salvar_json_rest(
        nome,
        {
            "config": config, "cidade": args.cidade, "combustivel": args.combustivel,
            "rapido": args.rapido, "latencia_base_ms": LATENCIA_BASE_MS,
            "consultas_por_cliente": consultas, "clientes": clientes, "resultados": dados,
        },
    )
    return {"nome": nome, "titulo": TITULO, "cabecalho": cab, "linhas": linhas}


def main(argv=None) -> dict:
    ap = s.parser_rest(__doc__.splitlines()[0], rodadas_padrao=5)
    args = ap.parse_args(argv)
    c.validar_dados(args.cidade, args.combustivel)
    return executar(args)


if __name__ == "__main__":
    main()
