"""Saídas dos experimentos REST: JSON, PNG e tabela Markdown em `resultados/rest/`."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from experimentos import _comum
from experimentos.rest._ambiente import PASTA


def nome_saida(base: str, rapido: bool) -> str:
    return f"{base}_rapido" if rapido else base


def salvar_tabela_md(nome: str, titulo: str, cabecalho: list[str], linhas: list[list[Any]]) -> Path:
    PASTA.mkdir(parents=True, exist_ok=True)
    caminho = PASTA / f"{nome}_tabela.md"
    corpo = [
        f"# {titulo}",
        "",
        "| " + " | ".join(cabecalho) + " |",
        "|" + "|".join("---" for _ in cabecalho) + "|",
        *["| " + " | ".join(str(c) for c in linha) + " |" for linha in linhas],
        "",
    ]
    caminho.write_text("\n".join(corpo), encoding="utf-8")
    print(f"→ tabela: {nome}_tabela.md")
    return caminho


def parser_rest(descricao: str, rodadas_padrao: int) -> argparse.ArgumentParser:
    ap = _comum.parser_base(descricao)
    ap.add_argument("--rodadas", type=int, default=rodadas_padrao)
    ap.add_argument("--rapido", action="store_true", help="menos rodadas/pontos (só confere o funcionamento)")
    return ap


def salvar_json_rest(nome: str, dados: dict[str, Any]) -> Path:
    return _comum.salvar_json(nome, dados, pasta=PASTA)


def salvar_fig_rest(fig: Any, nome: str) -> Path:
    return _comum.salvar_fig(fig, nome, pasta=PASTA)
