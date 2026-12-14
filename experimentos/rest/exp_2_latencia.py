"""Experimento 2 (REST) — latência da rede.

Atraso artificial em só um posto (D) ou em todos, de 0 a 8000 ms, nas duas
estratégias. Mostra o efeito do timeout de 5 s.
"""

from __future__ import annotations

from experimentos import _comum as c
from experimentos.rest import _saida as s
from experimentos.rest._ambiente import AmbienteRest
from src import protocolo as p

NOME = "exp_2_latencia"
TITULO = "Experimento 2 — Latência da rede (REST)"
ESTRATEGIAS = (p.ESTRATEGIA_SEQUENCIAL, p.ESTRATEGIA_CONCORRENTE)
CENARIOS = {"so_D": ["D"], "todos": ["A", "B", "C", "D"]}
ROTULO_CEN = {"so_D": "Só o posto D", "todos": "Todos os postos"}
TIMEOUT_MS = 5000


def executar(args) -> dict:
    niveis = [0, 1000, 8000] if args.rapido else [0, 250, 500, 1000, 2000, 4000, 8000]
    rodadas = 1 if args.rapido else min(args.rodadas, 3)
    dados: dict = {cen: {e: {} for e in ESTRATEGIAS} for cen in CENARIOS}

    def medir(amb, alvos, nivel, e, n_rodadas, aquecer):
        amb.simular(alvos, latencia_ms=nivel)
        if aquecer:
            amb.consultar(args.cidade, args.combustivel, e)
        amostras = []
        for _ in range(n_rodadas):
            r = amb.consultar(args.cidade, args.combustivel, e)
            amostras.append(
                {
                    "tempo_ms": float(r["tempo_ms"]),
                    "resultados": len(r["resultados"]),
                    "indisponiveis": [x["posto"] for x in r["indisponiveis"]],
                }
            )
        return amostras

    # Acima do timeout cada consulta falha e o circuit breaker abre na 3ª falha seguida, o que
    # distorceria a medida. Por isso nesses pontos há no máximo 2 consultas por estratégia,
    # sem aquecimento, e depois uma consulta sem atraso que zera a contagem de falhas.
    with AmbienteRest(tag=NOME) as amb:
        config = amb.config()
        for cen, alvos in CENARIOS.items():
            for nivel in niveis:
                lento = nivel >= TIMEOUT_MS
                for e in ESTRATEGIAS:
                    n = min(rodadas, 2) if lento else rodadas
                    dados[cen][e][str(nivel)] = medir(amb, alvos, nivel, e, n, not lento)
                    if lento:
                        amb.simular(alvos, latencia_ms=0)
                        amb.consultar(args.cidade, args.combustivel, e)  # sucesso zera as falhas
                        falhas = max(v["falhas_consecutivas"] for v in amb.estados().values())
                        assert falhas == 0, f"circuito acumulou falhas ({falhas}) no ponto {cen}/{nivel}"
                amb.simular(alvos, latencia_ms=0)

    media = {
        cen: {e: [c.estatisticas([a["tempo_ms"] for a in dados[cen][e][str(n)]])["media"] for n in niveis] for e in ESTRATEGIAS}
        for cen in CENARIOS
    }
    cab = ["Cenário", "Latência (ms)", "Seq. (ms)", "Conc. (ms)", "Speedup", "Resultado"]
    linhas = []
    for cen in CENARIOS:
        for i, n in enumerate(niveis):
            seq, con = media[cen][p.ESTRATEGIA_SEQUENCIAL][i], media[cen][p.ESTRATEGIA_CONCORRENTE][i]
            ult = dados[cen][p.ESTRATEGIA_CONCORRENTE][str(n)][-1]
            res = "completo" if not ult["indisponiveis"] else f"parcial ({','.join(ult['indisponiveis'])} fora)"
            linhas.append([ROTULO_CEN[cen], n, seq, con, round(seq / con, 2) if con else 0, res])
    print(c.tabela(cab, linhas))

    nome = s.nome_saida(NOME, args.rapido)
    plt = c.pyplot()
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, cen in zip(axs, CENARIOS):
        for e in ESTRATEGIAS:
            ax.plot(niveis, media[cen][e], marker="o", label=c.ROTULO[e], color=c.COR[e])
        ax.axvline(TIMEOUT_MS, color="gray", linestyle="--", label="Timeout (5 s)")
        ax.set_title(ROTULO_CEN[cen])
        ax.set_xlabel("Latência artificial (ms)")
    axs[0].set_ylabel("Tempo médio da consulta (ms)")
    axs[0].legend()
    s.salvar_fig_rest(fig, f"{nome}_tempo")

    fig, ax = plt.subplots(figsize=(6, 4.2))
    for cen in CENARIOS:
        sp = [a / b if b else 0 for a, b in zip(media[cen][p.ESTRATEGIA_SEQUENCIAL], media[cen][p.ESTRATEGIA_CONCORRENTE])]
        ax.plot(niveis, sp, marker="o", label=ROTULO_CEN[cen])
    ax.axvline(TIMEOUT_MS, color="gray", linestyle="--")
    ax.set_xlabel("Latência artificial (ms)")
    ax.set_ylabel("Speedup (sequencial / concorrente)")
    ax.legend()
    s.salvar_fig_rest(fig, f"{nome}_speedup")

    s.salvar_tabela_md(nome, TITULO, cab, linhas)
    s.salvar_json_rest(
        nome,
        {
            "config": config, "cidade": args.cidade, "combustivel": args.combustivel,
            "niveis_ms": niveis, "rodadas": rodadas, "rapido": args.rapido,
            "brutos": dados, "media_ms": media,
        },
    )
    return {"nome": nome, "titulo": TITULO, "cabecalho": cab, "linhas": linhas}


def main(argv=None) -> dict:
    ap = s.parser_rest(__doc__.splitlines()[0], rodadas_padrao=3)
    args = ap.parse_args(argv)
    c.validar_dados(args.cidade, args.combustivel)
    return executar(args)


if __name__ == "__main__":
    main()
