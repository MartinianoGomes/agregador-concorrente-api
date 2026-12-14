"""Experimento 6 (REST) — recuperação do serviço.

O processo de D é encerrado; 3 consultas abrem o circuito (resultado parcial); D é
reiniciado SEM reiniciar o backend; consultas a cada 1 s até D voltar.
"""

from __future__ import annotations

import time

from experimentos import _comum as c
from experimentos.rest import _saida as s
from experimentos.rest._ambiente import AmbienteRest, consultar_medindo
from experimentos.rest._analise import transicoes_circuito, veredito
from src import protocolo as p

NOME = "exp_6_recuperacao"
TITULO = "Experimento 6 — Recuperação do serviço (REST)"
CB_ESPERA_S = 3.0
LIMITE_S = 60.0


def _status_d(resp: dict) -> tuple[str | None, str | None]:
    d = next((r for r in resp["indisponiveis"] + resp["resultados"] if r["posto"] == "D"), {})
    return d.get("status"), d.get("mensagem")


def executar(args) -> dict:
    linha: list[dict] = []
    with AmbienteRest(tag=NOME, cb_espera_s=CB_ESPERA_S) as amb:
        config = amb.config()
        pid_antes = amb.pid_backend
        amb.parar_posto("D")
        t_ref = time.monotonic()

        def consulta(fase: str) -> dict:
            resp, _ = consultar_medindo(amb, args.cidade, args.combustivel, p.ESTRATEGIA_CONCORRENTE)
            status, msg = _status_d(resp)
            reg = {
                "fase": fase,
                "t_s": round(time.monotonic() - t_ref, 2),
                "tempo_ms": float(resp["tempo_ms"]),
                "status_D": status,
                "mensagem_D": msg,
                "estado_circuito": amb.estados()["D"]["estado"],
                "resultados": len(resp["resultados"]),
            }
            linha.append(reg)
            return reg

        for _ in range(3):
            consulta("D fora")
        amb.iniciar_posto("D")
        t_reinicio = time.monotonic()
        recuperou_em = None
        while time.monotonic() - t_reinicio < LIMITE_S:
            reg = consulta("D reiniciado")
            if reg["status_D"] == "sucesso":
                recuperou_em = round(time.monotonic() - t_reinicio, 2)
                break
            time.sleep(1.0)
        pid_depois = amb.pid_backend
        trans = transicoes_circuito(amb.eventos(), "D")

    checks = {
        "circuito_abriu": ("closed", "open") in trans,
        "resultado_parcial_com_d_fora": all(l["resultados"] == 3 for l in linha if l["fase"] == "D fora"),
        "recuperou": recuperou_em is not None,
        "circuito_fechou": bool(trans) and trans[-1] == ("half_open", "closed"),
        "backend_nao_reiniciou": pid_antes == pid_depois,
    }
    cab = ["Fase", "t (s)", "Tempo (ms)", "Status de D", "Circuito de D"]
    linhas = [[l["fase"], l["t_s"], l["tempo_ms"], l["status_D"], l["estado_circuito"]] for l in linha]
    print(c.tabela(cab, linhas))
    print("Transições de D:", trans)
    print("Tempo de recuperação (s):", recuperou_em, "| PID do backend constante:", pid_antes == pid_depois)
    print("Critérios:", checks, "->", veredito(checks))

    nome = s.nome_saida(NOME, args.rapido)
    cores = {"sucesso": "#009E73", "indisponivel": "#D55E00", "timeout": "#E69F00", "erro": "#CC79A7"}
    plt = c.pyplot()
    fig, ax = plt.subplots(figsize=(9, 3.8))
    ax.scatter(
        [l["t_s"] for l in linha], [l["estado_circuito"] for l in linha],
        c=[cores.get(l["status_D"], "gray") for l in linha], s=80,
    )
    ax.axvline(t_reinicio - t_ref, color="gray", linestyle="--", label="D reiniciado")
    ax.set_xlabel("Tempo desde o encerramento de D (s)")
    ax.set_ylabel("Estado do circuito de D")
    ax.set_title("Recuperação de D (cor: verde = D respondeu; vermelho = D indisponível)")
    ax.legend()
    s.salvar_fig_rest(fig, f"{nome}_linha_do_tempo")

    s.salvar_tabela_md(nome, TITULO, cab, linhas)
    s.salvar_json_rest(
        nome,
        {
            "config": config, "cidade": args.cidade, "combustivel": args.combustivel,
            "rapido": args.rapido, "linha_do_tempo": linha, "transicoes_D": trans,
            "tempo_recuperacao_s": recuperou_em, "pid_backend_antes": pid_antes,
            "pid_backend_depois": pid_depois, "pid_constante": pid_antes == pid_depois,
            "checks": checks, "veredito": veredito(checks),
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
