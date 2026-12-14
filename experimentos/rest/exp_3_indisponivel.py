"""Experimento 3 (REST) — serviço indisponível.

Cenários (nas duas estratégias): (A) D indisponível antes da consulta; (B) o processo
de D é encerrado durante a consulta; (C) D pendurado (atraso maior que o timeout).
"""

from __future__ import annotations

import threading
import time

import httpx

from experimentos import _comum as c
from experimentos.rest import _saida as s
from experimentos.rest._ambiente import AmbienteRest, consultar_medindo
from experimentos.rest._analise import tempo_por_posto, veredito
from src import protocolo as p

NOME = "exp_3_indisponivel"
TITULO = "Experimento 3 — Serviço indisponível (REST)"
ESTRATEGIAS = (p.ESTRATEGIA_SEQUENCIAL, p.ESTRATEGIA_CONCORRENTE)
CENARIOS = {
    "A_indisponivel_antes": "D indisponível antes da consulta",
    "B_morto_durante": "processo de D encerrado durante a consulta",
    "C_pendurado": "D pendurado (8 s > timeout de 5 s)",
}
TODOS = ["A", "B", "C", "D"]


def checks_cenario(resp: dict | None, eventos: list[dict]) -> dict[str, bool]:
    """Critérios de aprovação de um cenário (resp None = a API não respondeu 200)."""
    if resp is None:
        return {"http_200": False, "tres_postos_ok": False, "parcial": False, "falha_registrada": False}
    ok = {r["posto"] for r in resp["resultados"] if r.get("status") == "sucesso"}
    fora = {r["posto"] for r in resp["indisponiveis"]}
    return {
        "http_200": True,
        "tres_postos_ok": {"A", "B", "C"} <= ok,
        "parcial": "D" in fora and "D" not in ok,
        "falha_registrada": any(
            e.get("tipo") == "tentativa" and e.get("posto") == "D" and e.get("resultado") != "sucesso"
            for e in eventos
        ),
    }


def _consulta(amb, args, est, matar_apos_s: float | None = None):
    """Uma consulta medida; devolve (resposta|None, eventos). Opcionalmente mata D no meio."""
    if matar_apos_s is not None:
        threading.Timer(matar_apos_s, amb.parar_posto, args=("D",)).start()
    try:
        return consultar_medindo(amb, args.cidade, args.combustivel, est)
    except httpx.HTTPError:
        return None, []


def _restaurar(amb, args, est) -> None:
    """Volta ao normal e zera as falhas do circuito de D com uma consulta bem-sucedida."""
    amb.iniciar_posto("D") if amb.procs["D"].poll() is not None else None
    amb.simular(TODOS, indisponivel=False, latencia_ms=0)
    amb.consultar(args.cidade, args.combustivel, est)
    assert amb.estados()["D"]["falhas_consecutivas"] == 0


def executar(args) -> dict:
    resultados = []
    with AmbienteRest(tag=NOME) as amb:
        config = amb.config()
        for cen in CENARIOS:
            for est in ESTRATEGIAS:
                matar = None
                if cen == "A_indisponivel_antes":
                    amb.simular(["D"], indisponivel=True)
                elif cen == "B_morto_durante":
                    amb.simular(TODOS, latencia_ms=1500)
                    matar = 0.5
                else:
                    amb.simular(["D"], latencia_ms=8000)
                t0 = time.monotonic()
                resp, ev = _consulta(amb, args, est, matar)
                tempo = round((time.monotonic() - t0) * 1000, 1)
                checks = checks_cenario(resp, ev)
                resultados.append(
                    {
                        "cenario": cen,
                        "estrategia": est,
                        "tempo_ms": tempo,
                        "por_posto": tempo_por_posto(ev),
                        "indisponiveis": [x["posto"] + ": " + str(x.get("mensagem")) for x in (resp or {}).get("indisponiveis", [])],
                        "checks": checks,
                        "veredito": veredito(checks),
                        "eventos_D": [e for e in ev if e.get("posto") == "D"],
                    }
                )
                time.sleep(0.5)
                _restaurar(amb, args, est)

    cab = ["Cenário", "Estratégia", "Tempo (ms)", "Posto D (ms)", "Parcial", "Falha registrada", "Veredito"]
    linhas = [
        [
            CENARIOS[r["cenario"]], c.ROTULO[r["estrategia"]], r["tempo_ms"],
            None if r["por_posto"]["D"] is None else round(r["por_posto"]["D"], 1), "sim" if r["checks"]["parcial"] else "não",
            "sim" if r["checks"]["falha_registrada"] else "não", r["veredito"],
        ]
        for r in resultados
    ]
    print(c.tabela(cab, linhas))

    nome = s.nome_saida(NOME, args.rapido)
    plt = c.pyplot()
    fig, ax = plt.subplots(figsize=(9, 4.2))
    larg = 0.38
    for i, e in enumerate(ESTRATEGIAS):
        ys = [next(r["tempo_ms"] for r in resultados if r["cenario"] == cen and r["estrategia"] == e) for cen in CENARIOS]
        ax.bar([k + (i - 0.5) * larg for k in range(len(CENARIOS))], ys, larg, label=c.ROTULO[e], color=c.COR[e])
    ax.set_xticks(range(len(CENARIOS)), ["A: fora\nantes", "B: morto\ndurante", "C: pendurado"])
    ax.set_ylabel("Tempo da consulta (ms)")
    ax.set_title("Tempo de resposta com D indisponível")
    ax.legend()
    s.salvar_fig_rest(fig, f"{nome}_tempos")

    s.salvar_tabela_md(nome, TITULO, cab, linhas)
    s.salvar_json_rest(
        nome,
        {
            "config": config, "cidade": args.cidade, "combustivel": args.combustivel,
            "rapido": args.rapido, "resultados": resultados,
            "veredito_geral": veredito({f"{r['cenario']}/{r['estrategia']}": r["veredito"] == "PASS" for r in resultados}),
        },
    )
    return {"nome": nome, "titulo": TITULO, "cabecalho": cab, "linhas": linhas}


def main(argv=None) -> dict:
    ap = s.parser_rest(__doc__.splitlines()[0], rodadas_padrao=1)
    args = ap.parse_args(argv)
    c.validar_dados(args.cidade, args.combustivel)
    return executar(args)


if __name__ == "__main__":
    main()
