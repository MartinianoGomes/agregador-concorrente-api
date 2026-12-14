"""Primitivas de resiliência: circuit breaker, esperas de retry e configuração."""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

from src.api.core.logging import get_logger

log = get_logger(__name__)


class EstadoCircuito(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass(frozen=True)
class ResilienciaConfig:
    """Parâmetros de retry e circuit breaker."""

    retry_tentativas: int = 3  # inclui a primeira tentativa
    retry_espera_s: float = 0.2  # espera base; dobra a cada tentativa
    cb_limite_falhas: int = 3  # falhas consecutivas para abrir o circuito
    cb_espera_s: float = 10.0  # tempo em OPEN antes de testar em HALF-OPEN

    @classmethod
    def from_settings(cls, settings: Any) -> "ResilienciaConfig":
        return cls(
            retry_tentativas=settings.retry_tentativas,
            retry_espera_s=settings.retry_espera_s,
            cb_limite_falhas=settings.cb_limite_falhas,
            cb_espera_s=settings.cb_espera_s,
        )


def esperas_retry(tentativas: int, base_s: float) -> list[float]:
    """Esperas entre tentativas: `tentativas - 1` valores, dobrando a partir de `base_s`."""
    return [base_s * (2**i) for i in range(max(0, tentativas - 1))]


class CircuitBreaker:
    """Circuit breaker de um posto: CLOSED -> OPEN -> HALF_OPEN -> CLOSED/OPEN.

    Não faz I/O nem usa locks: foi pensado para o event loop do asyncio, onde
    `permitir()` e o registro do resultado não são interrompidos entre si.
    """

    def __init__(
        self,
        nome: str,
        limite_falhas: int,
        espera_abertura_s: float,
        relogio: Callable[[], float] = time.monotonic,
        ao_mudar: Callable[[EstadoCircuito, EstadoCircuito, int], None] | None = None,
    ) -> None:
        self.nome = nome
        self._ao_mudar = ao_mudar
        self._limite_falhas = limite_falhas
        self._espera_abertura_s = espera_abertura_s
        self._relogio = relogio
        self._estado = EstadoCircuito.CLOSED
        self._falhas = 0
        self._aberto_em = 0.0
        self._teste_em_andamento = False

    def _mudar(self, novo: EstadoCircuito) -> None:
        if novo is self._estado:
            return
        nivel = log.warning if novo is EstadoCircuito.OPEN else log.info
        nivel("Posto %s: circuito %s -> %s", self.nome, self._estado.value, novo.value)
        anterior, self._estado = self._estado, novo
        if self._ao_mudar is not None:
            self._ao_mudar(anterior, novo, self._falhas)

    def permitir(self) -> bool:
        """Diz se uma chamada ao posto pode ser feita agora."""
        if self._estado is EstadoCircuito.CLOSED:
            return True
        if self._estado is EstadoCircuito.OPEN:
            if self._relogio() - self._aberto_em < self._espera_abertura_s:
                return False
            self._mudar(EstadoCircuito.HALF_OPEN)
            self._teste_em_andamento = True
            return True
        # HALF_OPEN: só uma chamada de teste por vez
        if self._teste_em_andamento:
            return False
        self._teste_em_andamento = True
        return True

    def registrar_sucesso(self) -> None:
        self._falhas = 0
        self._teste_em_andamento = False
        self._mudar(EstadoCircuito.CLOSED)

    def registrar_falha(self) -> None:
        if self._estado is EstadoCircuito.HALF_OPEN:
            self._abrir()
            return
        self._falhas += 1
        if self._estado is EstadoCircuito.CLOSED and self._falhas >= self._limite_falhas:
            self._abrir()

    def cancelar_teste(self) -> None:
        """Libera a vaga da chamada de teste quando ela foi cancelada sem resultado."""
        self._teste_em_andamento = False

    def _abrir(self) -> None:
        self._aberto_em = self._relogio()
        self._teste_em_andamento = False
        self._mudar(EstadoCircuito.OPEN)

    def snapshot(self) -> dict[str, Any]:
        proxima = None
        if self._estado is EstadoCircuito.OPEN:
            proxima = max(
                0.0, self._espera_abertura_s - (self._relogio() - self._aberto_em)
            )
        return {
            "estado": self._estado,
            "falhas_consecutivas": self._falhas,
            "proxima_tentativa_em_s": proxima,
        }
