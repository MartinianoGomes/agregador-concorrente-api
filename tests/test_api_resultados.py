"""Testes de API para consulta_id, /resultados, pivô por posto e /indice (sem postos reais)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from src.api.dependencies import get_consulta_store, get_posto_client
from src.api.main import create_app
from src.api.schemas.consulta import PostoResultado
from src.api.services.consulta_store import ConsultaStore


def respostas_padrao() -> list[PostoResultado]:
    return [
        PostoResultado(posto="A", preco=6.19, status="sucesso"),
        PostoResultado(posto="B", preco=6.09, status="sucesso"),
        PostoResultado(posto="C", preco=None, status="nao_atendida"),
        PostoResultado(posto="D", preco=None, status="timeout"),
    ]


class FakePostoClient:
    """Substitui o PostoClient real: devolve respostas fixas, sem rede."""

    def __init__(self, respostas: list[PostoResultado] | None = None) -> None:
        self.respostas = respostas if respostas is not None else respostas_padrao()

    async def consultar_todos(
        self, combustivel: str, cidade: str, concorrente: bool = True
    ) -> list[PostoResultado]:
        return list(self.respostas)


class ClienteQuebrado:
    async def consultar_todos(self, combustivel: str, cidade: str, concorrente: bool = True):
        raise RuntimeError("falha simulada")


def montar_client(store: ConsultaStore, posto_client) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_posto_client] = lambda: posto_client
    app.dependency_overrides[get_consulta_store] = lambda: store
    return TestClient(app)


@pytest.fixture
def store() -> ConsultaStore:
    return ConsultaStore(max_itens=1000)


@pytest.fixture
def client(store: ConsultaStore) -> TestClient:
    return montar_client(store, FakePostoClient())


PARAMS = {"combustivel": "etanol", "cidade": "Belém"}


class TestConsultaId:
    def test_get_combinar_devolve_consulta_id(self, client: TestClient):
        resp = client.get("/api/consultas/combinar", params=PARAMS)
        assert resp.status_code == 200
        data = resp.json()
        assert re.fullmatch(r"[0-9a-f]{32}", data["consulta_id"])
        assert data["criada_em"]
        assert data["menor_preco"] == {"posto": "B", "preco": 6.09}
        assert [r["posto"] for r in data["resultados"]] == ["B", "A"]

    def test_post_combinar_devolve_consulta_id(self, client: TestClient):
        resp = client.post("/api/consultas/combinar", json=PARAMS)
        assert resp.status_code == 200
        data = resp.json()
        assert re.fullmatch(r"[0-9a-f]{32}", data["consulta_id"])
        assert data["menor_preco"] == {"posto": "B", "preco": 6.09}

    def test_duas_consultas_geram_ids_diferentes(self, client: TestClient):
        a = client.get("/api/consultas/combinar", params=PARAMS).json()["consulta_id"]
        b = client.get("/api/consultas/combinar", params=PARAMS).json()["consulta_id"]
        assert a != b

    def test_consulta_fica_guardada_no_store(self, client: TestClient, store: ConsultaStore):
        cid = client.get("/api/consultas/combinar", params=PARAMS).json()["consulta_id"]
        assert store.obter(cid) is not None

    def test_falha_no_cliente_nao_salva_nada(self, store: ConsultaStore):
        client = montar_client(store, ClienteQuebrado())
        resp = client.get("/api/consultas/combinar", params=PARAMS)
        assert resp.status_code == 500
        assert len(store) == 0


def todos_indisponiveis() -> list[PostoResultado]:
    return [PostoResultado(posto=p, preco=None, status="timeout") for p in "ABCD"]


class TestResultadosPorId:
    def test_devolve_a_consulta_guardada(self, client: TestClient):
        original = client.get("/api/consultas/combinar", params=PARAMS).json()
        resp = client.get(f"/api/consultas/{original['consulta_id']}/resultados")
        assert resp.status_code == 200
        assert resp.json() == original

    def test_id_inexistente_404(self, client: TestClient):
        assert client.get("/api/consultas/nao-existe/resultados").status_code == 404

    def test_id_descartado_404(self):
        client = montar_client(ConsultaStore(max_itens=1), FakePostoClient())
        primeiro = client.get("/api/consultas/combinar", params=PARAMS).json()["consulta_id"]
        client.get("/api/consultas/combinar", params=PARAMS)
        assert client.get(f"/api/consultas/{primeiro}/resultados").status_code == 404

    def test_pivot_posto_inclui_todos_os_postos(self, client: TestClient):
        cid = client.get("/api/consultas/combinar", params=PARAMS).json()["consulta_id"]
        resp = client.get(f"/api/consultas/{cid}/resultados", params={"pivot": "posto"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["consulta_id"] == cid
        assert list(data["por_posto"].keys()) == ["A", "B", "C", "D"]
        assert data["por_posto"]["D"]["status"] == "timeout"
        assert data["por_posto"]["B"]["preco"] == 6.09
        assert data["menor_preco"]["posto"] == "B"

    def test_pivot_desconhecido_422(self, client: TestClient):
        cid = client.get("/api/consultas/combinar", params=PARAMS).json()["consulta_id"]
        resp = client.get(f"/api/consultas/{cid}/resultados", params={"pivot": "cidade"})
        assert resp.status_code == 422

    def test_todos_indisponiveis_ainda_consultavel(self, store: ConsultaStore):
        client = montar_client(store, FakePostoClient(todos_indisponiveis()))
        data = client.get("/api/consultas/combinar", params=PARAMS).json()
        assert data["resultados"] == []
        assert data["menor_preco"] is None
        resp = client.get(
            f"/api/consultas/{data['consulta_id']}/resultados", params={"pivot": "posto"}
        )
        assert resp.status_code == 200
        assert list(resp.json()["por_posto"].keys()) == ["A", "B", "C", "D"]
        assert resp.json()["menor_preco"] is None


class TestIndice:
    def test_lista_por_cidade_e_combustivel_mais_recente_primeiro(self, client: TestClient):
        a = client.get("/api/consultas/combinar", params=PARAMS).json()["consulta_id"]
        b = client.post("/api/consultas/combinar", json=PARAMS).json()["consulta_id"]
        resp = client.get("/api/consultas/indice", params={"cidade": "belem", "combustivel": "etanol"})
        assert resp.status_code == 200
        itens = resp.json()
        assert [i["consulta_id"] for i in itens] == [b, a]
        assert set(itens[0]) == {"consulta_id", "estrategia", "menor_preco", "tempo_ms", "criada_em"}
        assert itens[0]["estrategia"] == "concorrente"
        assert itens[0]["menor_preco"]["posto"] == "B"

    @pytest.mark.parametrize("cidade", ["BELÉM", "belem", "Belem", " Belém "])
    def test_ignora_acento_e_caixa(self, client: TestClient, cidade: str):
        cid = client.get("/api/consultas/combinar", params=PARAMS).json()["consulta_id"]
        resp = client.get("/api/consultas/indice", params={"cidade": cidade, "combustivel": "etanol"})
        assert [i["consulta_id"] for i in resp.json()] == [cid]

    def test_vazio_devolve_lista_vazia(self, client: TestClient):
        resp = client.get("/api/consultas/indice", params={"cidade": "Manaus", "combustivel": "etanol"})
        assert resp.status_code == 200
        assert resp.json() == []

    def test_combustivel_invalido_422(self, client: TestClient):
        resp = client.get("/api/consultas/indice", params={"cidade": "Belém", "combustivel": "querosene"})
        assert resp.status_code == 422

    def test_sem_parametros_422(self, client: TestClient):
        assert client.get("/api/consultas/indice").status_code == 422

    def test_rota_indice_nao_e_capturada_como_id(self, client: TestClient):
        resp = client.get("/api/consultas/indice", params={"cidade": "Belém", "combustivel": "etanol"})
        assert resp.status_code != 404
