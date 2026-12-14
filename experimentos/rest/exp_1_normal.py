"""Experimento 1 (REST) — funcionamento normal.

10 rodadas por estratégia (após 1 de aquecimento): tempo total e tempo individual
de cada posto (vindo dos eventos `tentativa` do backend).
"""

from __future__ import annotations

from experimentos import _comum as c
from experimentos.rest import _saida as s
from experimentos.rest._ambiente import AmbienteRest, consultar_medindo
from experimentos.rest._analise import NOMES, tempo_por_posto
from src import protocolo as p

NOME = "exp_1_normal"
TITULO = "Experimento 1 — Funcionamento normal (REST)"
ESTRATEGIAS = (p.ESTRATEGIA_SEQUENCIAL, p.ESTRATEGIA_CONCORRENTE)


def executar(args) -> dict:
    rodadas = 3 if args.rapido else args.rodadas
    dados: dict = {}
    with AmbienteRest(tag=NOME) as amb:
        config = amb.config()
        for est in ESTRATEGIAS:
            consultar_medindo(amb, args.cidade, args.combustivel, est)  # aquecimento
            lista = []
            for _ in range(rodadas):
                resp, ev = consultar_medindo(amb, args.cidade, args.combustivel, est)
                lista.append(
                    {
                        "tempo_ms": float(resp["tempo_ms"]),
                        "por_posto": tempo_por_posto(ev),
                        "resultados": len(resp["resultados"]),
                        "indisponiveis": len(resp["indisponiveis"]),
                    }
                )
            dados[est] = lista

    est_total = {e: c.estatisticas([r["tempo_ms"] for r in dados[e]]) for e in ESTRATEGIAS}
    est_posto = {
        e: {
            n: c.estatisticas([r["por_posto"][n] for r in dados[e] if r["por_posto"][n] is not None])
            for n in NOMES
        }
        for e in ESTRATEGIAS
    }

    cab = ["Estratégia", "Posto A (ms)", "Posto B (ms)", "Posto C (ms)", "Posto D (ms)", "Total médio (ms)", "Desvio", "p95"]
    linhas = [
        [c.ROTULO[e], *[est_posto[e][n]["media"] for n in NOMES], est_total[e]["media"], est_total[e]["desvio"], est_total[e]["p95"]]
        for e in ESTRATEGIAS
    ]
    print(c.tabela(cab, linhas))

    nome = s.nome_saida(NOME, args.rapido)
    plt = c.pyplot()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2))
    larg = 0.38
    for i, e in enumerate(ESTRATEGIAS):
        y = [est_posto[e][n]["media"] for n in NOMES] + [est_total[e]["media"]]
        x = [k + (i - 0.5) * larg for k in range(5)]
        ax1.bar(x, y, larg, label=c.ROTULO[e], color=c.COR[e])
    ax1.set_xticks(range(5), [*NOMES, "Total"])
    ax1.set_ylabel("Tempo médio (ms)")
    ax1.set_title("Tempo por posto e total")
    ax1.legend()
    bp = ax2.boxplot([[r["tempo_ms"] for r in dados[e]] for e in ESTRATEGIAS], patch_artist=True)
    for caixa, e in zip(bp["boxes"], ESTRATEGIAS):
        caixa.set_facecolor(c.COR[e])
    ax2.set_xticks([1, 2], [c.ROTULO[e] for e in ESTRATEGIAS])
    ax2.set_ylabel("Tempo total (ms)")
    ax2.set_title(f"Distribuição ({rodadas} rodadas)")
    s.salvar_fig_rest(fig, f"{nome}_tempos")

    s.salvar_tabela_md(nome, TITULO, cab, linhas)
    s.salvar_json_rest(
        nome,
        {
            "config": config,
            "cidade": args.cidade,
            "combustivel": args.combustivel,
            "rodadas": rodadas,
            "rapido": args.rapido,
            "brutos": dados,
            "estatisticas_total": est_total,
            "estatisticas_por_posto": est_posto,
        },
    )
    return {"nome": nome, "titulo": TITULO, "cabecalho": cab, "linhas": linhas}


def main(argv=None) -> dict:
    ap = s.parser_rest(__doc__.splitlines()[0], rodadas_padrao=10)
    args = ap.parse_args(argv)
    c.validar_dados(args.cidade, args.combustivel)
    return executar(args)


if __name__ == "__main__":
    main()
