"""Registro estruturado de eventos (tentativas, circuitos, consultas, simulações).

Cada evento vira uma linha JSON em arquivo (JSON Lines, para análise dos experimentos)
e fica num buffer circular em memória (para `GET /api/eventos`). Registrar nunca
levanta: um problema de escrita é logado e ignorado, para não afetar a consulta.
"""

from __future__ import annotations

import json
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.api.core.logging import get_logger

log = get_logger(__name__)


class RegistroEventos:
    """Buffer circular em memória + arquivo JSON Lines opcional. Thread-safe."""

    def __init__(self, caminho: Path | None = None, max_memoria: int = 500) -> None:
        self._caminho = caminho
        self._eventos: deque[dict[str, Any]] = deque(maxlen=max_memoria)
        self._lock = threading.Lock()

    def registrar(self, tipo: str, **campos: Any) -> dict[str, Any]:
        """Guarda um evento com `ts` (UTC, ISO 8601) e `tipo`, e o devolve."""
        evento: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "tipo": tipo,
            **campos,
        }
        with self._lock:
            self._eventos.append(evento)
            if self._caminho is not None:
                self._escrever(evento)
        return evento

    def _escrever(self, evento: dict[str, Any]) -> None:
        """Acrescenta uma linha ao arquivo. Chamar com o lock adquirido."""
        try:
            assert self._caminho is not None
            self._caminho.parent.mkdir(parents=True, exist_ok=True)
            with self._caminho.open("a", encoding="utf-8") as arquivo:
                arquivo.write(json.dumps(evento, ensure_ascii=False, default=str) + "\n")
        except Exception as e:  # noqa: BLE001 - registrar nunca pode quebrar a consulta
            log.warning("Não foi possível gravar o evento em %s: %s", self._caminho, e)

    def recentes(
        self, posto: str | None = None, tipo: str | None = None, limite: int = 100
    ) -> list[dict[str, Any]]:
        """Eventos do mais recente para o mais antigo, com filtros opcionais."""
        with self._lock:
            copia = list(self._eventos)
        filtrados = [
            e
            for e in reversed(copia)
            if (posto is None or e.get("posto") == posto)
            and (tipo is None or e.get("tipo") == tipo)
        ]
        return filtrados[:limite]
