"""Executa os 6 experimentos REST em sequência e grava `resultados/rest/RESUMO.md`.

Uso: python -m experimentos.rest.executar_todos [--rapido] [--cidade X] [--combustivel Y]
"""

from __future__ import annotations

import sys
import time
import traceback

from experimentos import _comum as c
from experimentos.rest import (
    exp_1_normal,
    exp_2_latencia,
    exp_3_indisponivel,
    exp_4_circuit_breaker,
    exp_5_simultaneas,
    exp_6_recuperacao,
)
from experimentos.rest import _saida as s
from experimentos.rest._ambiente import PASTA, TODAS_PORTAS
from experimentos.rest._analise import portas_ocupadas

EXPERIMENTOS = (
    exp_1_normal,
    exp_2_latencia,
    exp_3_indisponivel,
    exp_4_circuit_breaker,
    exp_5_simultaneas,
    exp_6_recuperacao,
)


def main(argv=None) -> None:
    ap = s.parser_rest(__doc__.splitlines()[0], rodadas_padrao=10)
    args = ap.parse_args(argv)
    ocupadas = portas_ocupadas(TODAS_PORTAS)
    if ocupadas:
        raise SystemExit(f"Porta(s) {ocupadas} em uso — há processos de uma execução anterior?")
    c.validar_dados(args.cidade, args.combustivel)

    secoes, falhas = [], []
    for mod in EXPERIMENTOS:
        print(f"\n===== {mod.__name__.rsplit('.', 1)[-1]} =====")
        t0 = time.monotonic()
        try:
            r = mod.executar(args)
        except BaseException as e:  # noqa: BLE001 - um experimento com erro não impede os demais
            if isinstance(e, KeyboardInterrupt):
                raise
            traceback.print_exc()
            falhas.append(mod.__name__)
            secoes.append(f"## {mod.TITULO}\n\nERRO: {e!r}\n")
            continue
        veredito = f"\n\nVeredito: **{r['veredito']}**" if r.get("veredito") else ""
        corpo = (PASTA / f"{r['nome']}_tabela.md").read_text(encoding="utf-8").split("\n", 1)[1]
        secoes.append(f"## {r['titulo']}\n{corpo}{veredito}\n\n_Duração: {time.monotonic() - t0:.0f} s_\n")

    PASTA.mkdir(parents=True, exist_ok=True)
    nome = "RESUMO_rapido.md" if args.rapido else "RESUMO.md"
    (PASTA / nome).write_text(
        f"# Resumo dos experimentos REST\n\nCidade: {args.cidade} · Combustível: {args.combustivel}"
        f" · Modo rápido: {args.rapido}\n\n" + "\n".join(secoes),
        encoding="utf-8",
    )
    print(f"\n→ resumo: resultados/rest/{nome}")
    if falhas:
        print("Experimentos com erro:", ", ".join(falhas))
        sys.exit(1)


if __name__ == "__main__":
    main()
