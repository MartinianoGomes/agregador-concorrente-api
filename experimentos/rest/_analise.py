"""Funções puras de análise dos experimentos REST (sem I/O de rede, testáveis)."""

from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Any, Iterable

NOMES = ("A", "B", "C", "D")


def eventos_novos(eventos: list, inicio: int) -> list:
    return eventos[inicio:]


def tempo_por_posto(eventos: list[dict]) -> dict[str, float | None]:
    """Soma de `tempo_ms` das tentativas de cada posto; None se não houve tentativa."""
    total: dict[str, float | None] = {n: None for n in NOMES}
    for e in eventos:
        if e.get("tipo") == "tentativa" and e.get("posto") in total:
            total[e["posto"]] = (total[e["posto"]] or 0.0) + float(e.get("tempo_ms", 0.0))
    return total


def tentativas_por_posto(eventos: list[dict]) -> dict[str, int]:
    cont = {n: 0 for n in NOMES}
    for e in eventos:
        if e.get("tipo") == "tentativa" and e.get("posto") in cont:
            cont[e["posto"]] += 1
    return cont


def transicoes_circuito(eventos: list[dict], posto: str) -> list[tuple[str, str]]:
    return [
        (e["de"], e["para"])
        for e in eventos
        if e.get("tipo") == "circuito" and e.get("posto") == posto
    ]


def estado_circuito(eventos: list[dict], posto: str, inicial: str = "closed") -> str:
    t = transicoes_circuito(eventos, posto)
    return t[-1][1] if t else inicial


def veredito(checks: dict[str, bool]) -> str:
    return "PASS" if all(checks.values()) else "FAIL"


def portas_ocupadas(portas: Iterable[int], host: str = "127.0.0.1") -> list[int]:
    ocupadas = []
    for porta in portas:
        try:
            with socket.create_connection((host, porta), timeout=0.3):
                ocupadas.append(porta)
        except OSError:
            pass
    return ocupadas


def ler_jsonl(caminho: Path) -> list[dict[str, Any]]:
    """Lê JSON Lines; arquivo ausente/vazio dá []; linha truncada é ignorada."""
    try:
        texto = Path(caminho).read_text(encoding="utf-8")
    except OSError:
        return []
    saida = []
    for linha in texto.splitlines():
        try:
            saida.append(json.loads(linha))
        except ValueError:
            continue
    return saida
