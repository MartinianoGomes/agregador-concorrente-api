"""Testes do CircuitBreaker, das esperas de retry e da configuração de resiliência."""

from __future__ import annotations

from src.api.core.config import get_settings
from src.api.services.resiliencia import (
    CircuitBreaker,
    EstadoCircuito,
    ResilienciaConfig,
    esperas_retry,
)


class FakeRelogio:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def novo(limite: int = 3, espera: float = 10.0) -> tuple[CircuitBreaker, FakeRelogio]:
    relogio = FakeRelogio()
    return CircuitBreaker("A", limite, espera, relogio=relogio), relogio


def abrir(cb: CircuitBreaker, n: int = 3) -> None:
    for _ in range(n):
        cb.registrar_falha()


def test_comeca_closed_e_permite():
    cb, _ = novo()
    snap = cb.snapshot()
    assert snap["estado"] == EstadoCircuito.CLOSED
    assert snap["falhas_consecutivas"] == 0
    assert snap["proxima_tentativa_em_s"] is None
    assert cb.permitir() is True


def test_abre_ao_atingir_o_limite():
    cb, _ = novo()
    cb.registrar_falha()
    cb.registrar_falha()
    assert cb.snapshot()["estado"] == EstadoCircuito.CLOSED
    assert cb.permitir() is True
    cb.registrar_falha()
    assert cb.snapshot()["estado"] == EstadoCircuito.OPEN
    assert cb.permitir() is False


def test_sucesso_zera_falhas_consecutivas():
    cb, _ = novo()
    cb.registrar_falha()
    cb.registrar_falha()
    cb.registrar_sucesso()
    cb.registrar_falha()
    snap = cb.snapshot()
    assert snap["estado"] == EstadoCircuito.CLOSED
    assert snap["falhas_consecutivas"] == 1


def test_open_recusa_ate_passar_a_espera():
    cb, relogio = novo()
    abrir(cb)
    relogio.t = 9.9
    assert cb.permitir() is False
    assert abs(cb.snapshot()["proxima_tentativa_em_s"] - 0.1) < 1e-9
    relogio.t = 10.0
    assert cb.permitir() is True


def test_half_open_libera_uma_chamada_de_teste():
    cb, relogio = novo()
    abrir(cb)
    relogio.t = 10.0
    assert cb.permitir() is True
    assert cb.snapshot()["estado"] == EstadoCircuito.HALF_OPEN
    assert cb.permitir() is False


def test_half_open_sucesso_fecha():
    cb, relogio = novo()
    abrir(cb)
    relogio.t = 10.0
    cb.permitir()
    cb.registrar_sucesso()
    snap = cb.snapshot()
    assert snap["estado"] == EstadoCircuito.CLOSED
    assert snap["falhas_consecutivas"] == 0
    assert cb.permitir() is True


def test_half_open_falha_reabre_e_reinicia_a_espera():
    cb, relogio = novo()
    abrir(cb)
    relogio.t = 10.0
    cb.permitir()
    cb.registrar_falha()
    assert cb.snapshot()["estado"] == EstadoCircuito.OPEN
    relogio.t = 10.0 + 9.9
    assert cb.permitir() is False
    relogio.t = 10.0 + 10.0
    assert cb.permitir() is True


def test_esperas_retry_crescentes():
    assert esperas_retry(3, 0.2) == [0.2, 0.4]
    assert esperas_retry(1, 0.2) == []
    assert esperas_retry(4, 1.0) == [1.0, 2.0, 4.0]


def test_config_from_settings_usa_os_campos():
    # Assume que o .env local não sobrescreve os padrões de resiliência.
    cfg = ResilienciaConfig.from_settings(get_settings())
    assert cfg.retry_tentativas == 3
    assert cfg.retry_espera_s == 0.2
    assert cfg.cb_limite_falhas == 3
    assert cfg.cb_espera_s == 10.0


def test_half_open_cancelamento_libera_novo_teste():
    # Se a consulta for cancelada durante a chamada de teste, o circuito não pode ficar preso.
    cb, relogio = novo()
    abrir(cb)
    relogio.t = 10.0
    assert cb.permitir() is True
    assert cb.permitir() is False
    cb.cancelar_teste()
    snap = cb.snapshot()
    assert snap["estado"] == EstadoCircuito.HALF_OPEN
    assert snap["falhas_consecutivas"] == 3  # o cancelamento não conta como falha nem sucesso
    assert cb.permitir() is True
