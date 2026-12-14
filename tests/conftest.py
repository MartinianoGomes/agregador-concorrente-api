"""Fixtures compartilhadas: a suíte nunca escreve o registro de eventos em resultados/."""

from __future__ import annotations

import pytest

from src.api import dependencies
from src.api.core.config import get_settings


@pytest.fixture(autouse=True)
def isolar_registro_de_eventos(monkeypatch: pytest.MonkeyPatch):
    """Desliga o arquivo de eventos e zera o singleton antes e depois de cada teste."""
    monkeypatch.setenv("EVENTOS_LOG_PATH", "")
    get_settings.cache_clear()
    dependencies._registro_eventos = None
    yield
    dependencies._registro_eventos = None
    get_settings.cache_clear()
