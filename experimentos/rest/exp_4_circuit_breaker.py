"""Experimento 4 (REST) — falhas recorrentes e Circuit Breaker.

D indisponível e 8 consultas seguidas: o circuito deve abrir na 3ª, recusar as
seguintes rapidamente, e, com D restaurado, passar por HALF-OPEN e voltar a CLOSED.
"""

from __future__ import annotations

import time

from experimentos import _comum as c
from experimentos.rest import _saida as s
from experimentos.rest._ambiente import AmbienteRest, consultar_medindo
from experimentos.rest._analise import tentativas_por_posto, transicoes_circuito, veredito
from src import protocolo as p

NOME = "exp_4_circuit_breaker"
TITULO = "Experimento 4 — Falhas recorrentes e Circuit Breaker (REST)"
CB_ESPERA_S = 3.0
CONSULTAS = 8


def checks_cb(linha: list[dict], transicoes: list[tuple[str, str]]) -> dict[str, bool]:
    abriu = [l["consulta"] for l in linha if l["estado_circuito"] == "open"]
    apos = [
        l for l in linha if abriu and l["consulta"] > abriu[0] and l.get("status_D") != "sucesso"
    ]
    return {
        "abre_na_3a": bool(abriu) and abriu[0] == 3,
        "bloqueio_rapido": bool(apos)
        and all(l["tempo_ms"] < 500 and "circuito aberto" in str(l["mensagem_D"]) for l in apos),
        "half_open_visto": ("open", "half_open") in transicoes,
        "fecha_no_fim": bool(transicoes) and transicoes[-1] == ("half_open", "closed"),
    }


def executar(args) -> dict:
    linha: list[dict] = []
    with AmbienteRest(tag=NOME, cb_espera_s=CB_ESPERA_S) as amb:
        config = amb.config()
        amb.simular(["D"], indisponivel=True)
        for i in range(1, CONSULTAS + 1):
            resp, ev = consultar_medindo(amb, args.cidade, args.combustivel, p.ESTRATEGIA_CONCORRENTE)
            d = next((r for r in resp["indisponiveis"] + resp["resultados"] if r["posto"] == "D"), {})
            linha.append(
                {
                    "consulta": i,
                    "tempo_ms": float(resp["tempo_ms"]),
                    "status_D": d.get("status"),
                    "mensagem_D": d.get("mensagem"),
                    "tentativas_D": tentativas_por_posto(ev)["D"],
                    "estado_circuito": amb.estados()["D"]["estado"],
                    "resultados": len(resp["resultados"]),
                }
            )
        # restaura D, espera o circuito e consulta até D voltar
        amb.simular(["D"], indisponivel=False)
        t_restaura = time.monotonic()
        time.sleep(CB_ESPERA_S + 0.5)
        for j in range(1, 6):
            resp, ev = consultar_medindo(amb, args.cidade, args.combustivel, p.ESTRATEGIA_CONCORRENTE)
            d = next((r for r in resp["indisponiveis"] + resp["resultados"] if r["posto"] == "D"), {})
            linha.append(
                {
                    "consulta": CONSULTAS + j,
                    "tempo_ms": float(resp["tempo_ms"]),
                    "status_D": d.get("status"),
                    "mensagem_D": d.get("mensagem"),
                    "tentativas_D": tentativas_por_posto(ev)["D"],
                    "estado_circuito": amb.estados()["D"]["estado"],
                    "resultados": len(resp["resultados"]),
                    "apos_restauracao_s": round(time.monotonic() - t_restaura, 2),
                }
            )
            if d.get("status") == "sucesso":
                break
            time.sleep(1.0)
        todos_eventos = amb.eventos()
        trans = transicoes_circuito(todos_eventos, "D")
        eventos_circuito = [e for e in todos_eventos if e.get("tipo") in ("circuito", "bloqueada") and e.get("posto") == "D"]

    checks = checks_cb(linha, trans)
    cab = ["Consulta", "Tempo (ms)", "Status de D", "Tentativas de D", "Circuito de D"]
    linhas = [[l["consulta"], l["tempo_ms"], l["status_D"], l["tentativas_D"], l["estado_circuito"]] for l in linha]
    print(c.tabela(cab, linhas))
    print("Transições de D:", trans)
    print("Critérios:", checks, "->", veredito(checks))

    nome = s.nome_saida(NOME, args.rapido)
    cores = {"closed": "#009E73", "open": "#D55E00", "half_open": "#E69F00"}
    plt = c.pyplot()
    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.bar([l["consulta"] for l in linha], [l["tempo_ms"] for l in linha], color=[cores[l["estado_circuito"]] for l in linha])
    ax.set_xlabel("Consulta (as 8 primeiras com D indisponível; depois, D restaurado)")
    ax.set_ylabel("Tempo da consulta (ms)")
    ax.set_title("Circuit Breaker de D (cor = estado do circuito após a consulta)")
    from matplotlib.patches import Patch

    ax.legend(handles=[Patch(color=v, label=k.upper().replace("_", "-")) for k, v in cores.items()])
    s.salvar_fig_rest(fig, f"{nome}_linha_do_tempo")

    s.salvar_tabela_md(nome, TITULO, cab, linhas)
    s.salvar_json_rest(
        nome,
        {
            "config": config, "cidade": args.cidade, "combustivel": args.combustivel,
            "rapido": args.rapido, "linha_do_tempo": linha, "transicoes_D": trans,
            "checks": checks, "veredito": veredito(checks), "eventos_circuito_D": eventos_circuito,
        },
    )
    return {"nome": nome, "titulo": TITULO, "cabecalho": cab, "linhas": linhas, "veredito": veredito(checks)}


def main(argv=None) -> dict:
    ap = s.parser_rest(__doc__.splitlines()[0], rodadas_padrao=1)
    args = ap.parse_args(argv)
    c.validar_dados(args.cidade, args.combustivel)
    return executar(args)


if __name__ == "__main__":
    main()
