"""Testes do posto HTTP: simulação de atraso e indisponibilidade em tempo de execução."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.services.posto_http import create_app

CSV = (
    "Municipio;Produto;CNPJ da Revenda;Valor de Venda;Data da Coleta\n"
    "BELEM;ETANOL;11.111.111/0001-11;4,99;02/01/2026\n"
)
CONSULTA = {"combustivel": "etanol", "cidade": "Belém"}


@pytest.fixture
def posto_app(tmp_path: Path):
    arquivo = tmp_path / "anp_posto_a.csv"
    arquivo.write_text(CSV, encoding="utf-8")
    return create_app("A", arquivo, latencia_ms=0)


@pytest.fixture
def client(posto_app) -> TestClient:
    return TestClient(posto_app)


def test_simulacao_estado_inicial(client: TestClient):
    resp = client.get("/admin/simulacao")
    assert resp.status_code == 200
    assert resp.json() == {"posto": "A", "indisponivel": False, "latencia_ms": 0}


def test_put_latencia_e_leitura(client: TestClient):
    resp = client.put("/admin/simulacao", json={"latencia_ms": 250})
    assert resp.status_code == 200
    assert resp.json()["latencia_ms"] == 250
    estado = client.get("/admin/simulacao").json()
    assert estado["latencia_ms"] == 250
    assert estado["indisponivel"] is False


def test_put_parcial_nao_altera_o_outro_campo(client: TestClient):
    client.put("/admin/simulacao", json={"latencia_ms": 100})
    client.put("/admin/simulacao", json={"indisponivel": True})
    estado = client.get("/admin/simulacao").json()
    assert estado["latencia_ms"] == 100
    assert estado["indisponivel"] is True


@pytest.mark.parametrize("corpo", [{}, {"latencia_ms": -1}, {"latencia_ms": 60001}])
def test_put_invalido_422_e_estado_inalterado(client: TestClient, corpo: dict):
    assert client.put("/admin/simulacao", json=corpo).status_code == 422
    assert client.get("/admin/simulacao").json() == {
        "posto": "A",
        "indisponivel": False,
        "latencia_ms": 0,
    }


def test_indisponivel_responde_status_indisponivel(client: TestClient):
    client.put("/admin/simulacao", json={"indisponivel": True})
    resp = client.get("/api/consulta", params=CONSULTA)
    assert resp.status_code == 200
    assert resp.json()["status"] == "indisponivel"


def test_endpoints_antigos_continuam(client: TestClient):
    assert client.post("/admin/indisponivel").status_code == 200
    assert client.get("/admin/simulacao").json()["indisponivel"] is True
    assert client.post("/admin/disponivel").status_code == 200
    assert client.get("/admin/simulacao").json()["indisponivel"] is False


def test_consulta_normal_devolve_preco(client: TestClient):
    dados = client.get("/api/consulta", params=CONSULTA).json()
    assert dados["status"] == "sucesso"
    assert dados["preco"] == 4.99


def test_latencia_aplicada_atrasa_a_consulta(client: TestClient):
    client.put("/admin/simulacao", json={"latencia_ms": 200})
    inicio = time.perf_counter()
    client.get("/api/consulta", params=CONSULTA)
    assert time.perf_counter() - inicio >= 0.2


def test_latencia_nao_bloqueia_health_nem_admin(posto_app):
    async def cenario() -> None:
        transport = httpx.ASGITransport(app=posto_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://posto") as c:
            await c.put("/admin/simulacao", json={"latencia_ms": 1000})
            consulta = asyncio.create_task(c.get("/api/consulta", params=CONSULTA))
            await asyncio.sleep(0.05)

            inicio = time.perf_counter()
            health = await c.get("/health")
            admin = await c.get("/admin/simulacao")
            assert time.perf_counter() - inicio < 0.6  # bem menos que a latência de 1 s
            assert health.status_code == 200 and admin.status_code == 200
            assert not consulta.done()

            resp = await consulta
            assert resp.json()["status"] == "sucesso"

    asyncio.run(cenario())
