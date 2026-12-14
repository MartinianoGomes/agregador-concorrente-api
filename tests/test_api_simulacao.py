"""Testes de GET/PUT /api/simulacao (proxy de simulação de falhas para os postos), sem rede real."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.dependencies import get_posto_client, get_registro_eventos
from src.api.main import create_app
from src.api.services.eventos import RegistroEventos
from src.api.services.posto_client import PostoClient
from src.api.services.resiliencia import ResilienciaConfig

NOMES = {6001: "A", 6002: "B", 6003: "C", 6004: "D"}


@dataclass
class Ambiente:
    """Postos falsos atrás de um MockTransport, e o app apontando para eles."""

    client: TestClient
    posto_client: PostoClient
    eventos: RegistroEventos
    estado: dict[int, dict] = field(default_factory=dict)
    chamadas: list[tuple[str, int, dict | None]] = field(default_factory=list)
    inalcancaveis: set[int] = field(default_factory=set)

    def portas_com_put(self) -> list[int]:
        return [porta for metodo, porta, _ in self.chamadas if metodo == "PUT"]


@pytest.fixture
def amb() -> Ambiente:
    estado = {p: {"indisponivel": False, "latencia_ms": 0} for p in NOMES}
    chamadas: list[tuple[str, int, dict | None]] = []
    inalcancaveis: set[int] = set()

    def handler(request: httpx.Request) -> httpx.Response:
        porta = request.url.port
        corpo = json.loads(request.content) if request.content else None
        chamadas.append((request.method, porta, corpo))
        if porta in inalcancaveis:
            raise httpx.ConnectError("sem rota")
        assert request.url.path == "/admin/simulacao"
        if request.method == "PUT":
            estado[porta].update(corpo)
        return httpx.Response(200, json={"posto": NOMES[porta], **estado[porta]})

    eventos = RegistroEventos()
    posto_client = PostoClient(
        config=ResilienciaConfig(),
        transport=httpx.MockTransport(handler),
        eventos=eventos,
    )
    asyncio.run(posto_client.__aenter__())

    app = create_app()
    app.dependency_overrides[get_posto_client] = lambda: posto_client
    app.dependency_overrides[get_registro_eventos] = lambda: eventos
    return Ambiente(TestClient(app), posto_client, eventos, estado, chamadas, inalcancaveis)


def test_get_agrega_os_quatro_postos(amb: Ambiente):
    resp = amb.client.get("/api/simulacao")
    assert resp.status_code == 200
    itens = resp.json()
    assert [i["posto"] for i in itens] == ["A", "B", "C", "D"]
    assert all(i["ok"] and i["indisponivel"] is False and i["latencia_ms"] == 0 for i in itens)
    assert all(i["erro"] is None for i in itens)


def test_get_com_um_posto_inalcancavel(amb: Ambiente):
    amb.inalcancaveis.add(6003)
    resp = amb.client.get("/api/simulacao")
    assert resp.status_code == 200
    itens = {i["posto"]: i for i in resp.json()}
    assert itens["C"]["ok"] is False
    assert itens["C"]["erro"]
    assert itens["C"]["indisponivel"] is None
    assert [itens[n]["ok"] for n in "ABD"] == [True, True, True]


def test_put_em_subconjunto_so_chama_esses_postos(amb: Ambiente):
    resp = amb.client.put("/api/simulacao", json={"postos": ["B", "D"], "latencia_ms": 800})
    assert resp.status_code == 200
    assert [i["posto"] for i in resp.json()] == ["B", "D"]
    assert all(i["latencia_ms"] == 800 for i in resp.json())
    assert sorted(amb.portas_com_put()) == [6002, 6004]


def test_put_parcial_so_envia_os_campos_informados(amb: Ambiente):
    amb.client.put("/api/simulacao", json={"postos": ["A"], "indisponivel": True})
    (corpo,) = [c for m, _, c in amb.chamadas if m == "PUT"]
    assert corpo == {"indisponivel": True}


def test_put_restaura_tudo(amb: Ambiente):
    amb.client.put("/api/simulacao", json={"postos": ["A", "B"], "indisponivel": True, "latencia_ms": 900})
    resp = amb.client.put(
        "/api/simulacao",
        json={"postos": ["A", "B", "C", "D"], "indisponivel": False, "latencia_ms": 0},
    )
    itens = resp.json()
    assert [i["posto"] for i in itens] == ["A", "B", "C", "D"]
    assert all(i["indisponivel"] is False and i["latencia_ms"] == 0 for i in itens)


def test_put_ordem_e_duplicados(amb: Ambiente):
    resp = amb.client.put("/api/simulacao", json={"postos": ["D", "A", "A"], "latencia_ms": 100})
    assert [i["posto"] for i in resp.json()] == ["A", "D"]
    assert sorted(amb.portas_com_put()) == [6001, 6004]  # uma única chamada ao posto A


@pytest.mark.parametrize(
    "corpo",
    [
        {"postos": [], "latencia_ms": 100},
        {"postos": ["E"], "latencia_ms": 100},
        {"postos": ["A"]},
        {"postos": ["A"], "latencia_ms": -1},
        {"postos": ["A"], "latencia_ms": 60001},
        {"latencia_ms": 100},
    ],
)
def test_put_invalido_422(amb: Ambiente, corpo: dict):
    assert amb.client.put("/api/simulacao", json=corpo).status_code == 422
    assert amb.portas_com_put() == []


def test_put_com_posto_inalcancavel_nao_derruba_os_outros(amb: Ambiente):
    amb.inalcancaveis.add(6003)
    resp = amb.client.put(
        "/api/simulacao", json={"postos": ["A", "B", "C", "D"], "latencia_ms": 300}
    )
    assert resp.status_code == 200
    itens = {i["posto"]: i for i in resp.json()}
    assert itens["C"]["ok"] is False and itens["C"]["erro"]
    assert all(itens[n]["ok"] and itens[n]["latencia_ms"] == 300 for n in "ABD")
    # só os postos que aplicaram a simulação geram evento
    assert sorted(e["posto"] for e in amb.eventos.recentes(tipo="simulacao")) == ["A", "B", "D"]


def test_simulacao_funciona_com_circuito_aberto(amb: Ambiente):
    for _ in range(3):
        amb.posto_client.breakers["B"].registrar_falha()
    assert amb.posto_client.estados()[1]["estado"].value == "open"
    resp = amb.client.put("/api/simulacao", json={"postos": ["B"], "indisponivel": False})
    assert resp.json()[0]["ok"] is True
    assert amb.portas_com_put() == [6002]


def test_put_registra_evento_simulacao(amb: Ambiente):
    amb.client.put("/api/simulacao", json={"postos": ["A", "D"], "indisponivel": True, "latencia_ms": 50})
    eventos = amb.eventos.recentes(tipo="simulacao")
    assert sorted(e["posto"] for e in eventos) == ["A", "D"]
    for e in eventos:
        assert e["indisponivel"] is True
        assert e["latencia_ms"] == 50
