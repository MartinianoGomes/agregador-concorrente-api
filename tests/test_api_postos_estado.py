"""Testes de GET /api/postos/estado (estado dos circuit breakers), sem rede."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.api.dependencies import get_posto_client
from src.api.main import create_app
from src.api.services.posto_client import PostoClient
from src.api.services.resiliencia import ResilienciaConfig


class FakeRelogio:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def relogio() -> FakeRelogio:
    return FakeRelogio()


@pytest.fixture
def posto_client(relogio: FakeRelogio) -> PostoClient:
    # Não entra no `async with`: o endpoint só lê o estado, não usa a rede.
    return PostoClient(relogio=relogio, config=ResilienciaConfig())


@pytest.fixture
def client(posto_client: PostoClient) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_posto_client] = lambda: posto_client
    return TestClient(app)


def por_posto(resp) -> dict[str, dict]:
    return {i["posto"]: i for i in resp.json()}


def abrir(posto_client: PostoClient, nome: str) -> None:
    for _ in range(3):
        posto_client.breakers[nome].registrar_falha()


def test_estado_inicial_lista_os_quatro_postos_fechados(client: TestClient):
    resp = client.get("/api/postos/estado")
    assert resp.status_code == 200
    itens = resp.json()
    assert [i["posto"] for i in itens] == ["A", "B", "C", "D"]
    for i in itens:
        assert i["estado"] == "closed"
        assert i["falhas_consecutivas"] == 0
        assert i["proxima_tentativa_em_s"] is None


def test_estado_mostra_circuito_aberto_e_tempo_restante(client: TestClient, posto_client: PostoClient):
    abrir(posto_client, "B")
    itens = por_posto(client.get("/api/postos/estado"))
    assert itens["B"]["estado"] == "open"
    assert itens["B"]["falhas_consecutivas"] == 3
    assert itens["B"]["proxima_tentativa_em_s"] == 10.0
    assert [itens[n]["estado"] for n in "ACD"] == ["closed"] * 3


def test_estado_com_circuito_em_half_open(
    client: TestClient, posto_client: PostoClient, relogio: FakeRelogio
):
    abrir(posto_client, "B")
    relogio.t = 10.0
    assert posto_client.breakers["B"].permitir() is True
    itens = por_posto(client.get("/api/postos/estado"))
    assert itens["B"]["estado"] == "half_open"
    assert itens["B"]["proxima_tentativa_em_s"] is None


def test_estado_acompanha_a_recuperacao(
    client: TestClient, posto_client: PostoClient, relogio: FakeRelogio
):
    abrir(posto_client, "B")
    relogio.t = 10.0
    posto_client.breakers["B"].permitir()
    posto_client.breakers["B"].registrar_sucesso()
    itens = por_posto(client.get("/api/postos/estado"))
    assert itens["B"]["estado"] == "closed"
    assert itens["B"]["falhas_consecutivas"] == 0
