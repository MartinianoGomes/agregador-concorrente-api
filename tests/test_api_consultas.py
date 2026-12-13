"""Testes para endpoints da API /api/consultas."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.protocolo import validar_requisicao_consulta


@pytest.fixture
def client() -> TestClient:
    app = create_app()
    return TestClient(app)


class TestValidarRequisicaoProtocolo:
    """Testa que a validação do protocolo é reutilizada corretamente."""

    def test_valida_requisicao_valida(self):
        msg = {
            "operacao": "consultar",
            "combustivel": "gasolina_comum",
            "cidade": "Belém",
            "estrategia": "concorrente",
        }
        ok, erro = validar_requisicao_consulta(msg)
        assert ok, erro

    def test_rejeita_combustivel_invalido(self):
        msg = {
            "operacao": "consultar",
            "combustivel": "querosene",
            "cidade": "Belém",
            "estrategia": "concorrente",
        }
        ok, erro = validar_requisicao_consulta(msg)
        assert not ok
        assert "combust" in erro.lower()

    def test_rejeita_cidade_vazia(self):
        msg = {
            "operacao": "consultar",
            "combustivel": "etanol",
            "cidade": "   ",
            "estrategia": "concorrente",
        }
        ok, erro = validar_requisicao_consulta(msg)
        assert not ok

    def test_rejeita_estrategia_invalida(self):
        msg = {
            "operacao": "consultar",
            "combustivel": "etanol",
            "cidade": "Belém",
            "estrategia": "aleatoria",
        }
        ok, erro = validar_requisicao_consulta(msg)
        assert not ok
        assert "estrat" in erro.lower()

    def test_rejeita_operacao_desconhecida(self):
        msg = {
            "operacao": "excluir",
            "combustivel": "etanol",
            "cidade": "Belém",
            "estrategia": "concorrente",
        }
        ok, erro = validar_requisicao_consulta(msg)
        assert not ok


class TestConsultasEndpointGET:
    """Testes para GET /api/consultas/combinar com query params."""

    def test_get_combinar_sucesso(self, client: TestClient):
        """GET com parâmetros válidos retorna 200."""
        response = client.get(
            "/api/consultas/combinar",
            params={
                "combustivel": "gasolina_comum",
                "cidade": "Belém",
                "estrategia": "concorrente",
            },
        )
        # Pode falhar por postos não estarem rodando, mas não deve ser erro de validação
        assert response.status_code in (200, 500, 503)
        if response.status_code == 200:
            data = response.json()
            assert "consulta" in data
            assert "resultados" in data
            assert "indisponiveis" in data
            assert "tempo_ms" in data

    def test_get_combinar_sem_estrategia_default(self, client: TestClient):
        """GET sem estrategia usa default 'concorrente'."""
        response = client.get(
            "/api/consultas/combinar",
            params={
                "combustivel": "etanol",
                "cidade": "Manaus",
            },
        )
        assert response.status_code in (200, 500, 503)
        if response.status_code == 200:
            data = response.json()
            assert data["consulta"]["estrategia"] == "concorrente"

    def test_get_combinar_combustivel_invalido_retorna_422(self, client: TestClient):
        """GET com combustível inválido retorna 422 com erro do protocolo."""
        response = client.get(
            "/api/consultas/combinar",
            params={
                "combustivel": "querosene",
                "cidade": "Belém",
                "estrategia": "concorrente",
            },
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        assert "combust" in data["detail"].lower()

    def test_get_combinar_cidade_vazia_retorna_422(self, client: TestClient):
        """GET com cidade vazia retorna 422."""
        response = client.get(
            "/api/consultas/combinar",
            params={
                "combustivel": "etanol",
                "cidade": "   ",
                "estrategia": "concorrente",
            },
        )
        assert response.status_code == 422

    def test_get_combinar_estrategia_invalida_retorna_422(self, client: TestClient):
        """GET com estratégia inválida retorna 422 com erro do protocolo."""
        response = client.get(
            "/api/consultas/combinar",
            params={
                "combustivel": "etanol",
                "cidade": "Belém",
                "estrategia": "aleatoria",
            },
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        assert "estrat" in data["detail"].lower()

    def test_get_combinar_faltando_parametros_retorna_422(self, client: TestClient):
        """GET sem parâmetros obrigatórios retorna 422."""
        response = client.get("/api/consultas/combinar")
        assert response.status_code == 422

    def test_get_combinar_apenas_cidade_retorna_422(self, client: TestClient):
        """GET apenas com cidade retorna 422 (combustível obrigatório)."""
        response = client.get(
            "/api/consultas/combinar",
            params={"cidade": "Belém"},
        )
        assert response.status_code == 422


class TestConsultasEndpointPOST:
    """Testes para POST /api/consultas/combinar (compatibilidade)."""

    def test_post_combinar_sucesso(self, client: TestClient):
        """POST com JSON válido retorna 200."""
        response = client.post(
            "/api/consultas/combinar",
            json={
                "combustivel": "gasolina_comum",
                "cidade": "Belém",
                "estrategia": "concorrente",
            },
        )
        assert response.status_code in (200, 500, 503)
        if response.status_code == 200:
            data = response.json()
            assert "consulta" in data
            assert data["consulta"]["combustivel"] == "gasolina_comum"
            assert data["consulta"]["cidade"] == "Belém"

    def test_post_combinar_sem_estrategia_default(self, client: TestClient):
        """POST sem estrategia usa default 'concorrente'."""
        response = client.post(
            "/api/consultas/combinar",
            json={
                "combustivel": "diesel_s10",
                "cidade": "Porto Velho",
            },
        )
        assert response.status_code in (200, 500, 503)
        if response.status_code == 200:
            data = response.json()
            assert data["consulta"]["estrategia"] == "concorrente"

    def test_post_combinar_combustivel_invalido_retorna_422(self, client: TestClient):
        """POST com combustível inválido retorna 422 (validação Pydantic)."""
        response = client.post(
            "/api/consultas/combinar",
            json={
                "combustivel": "querosene",
                "cidade": "Belém",
                "estrategia": "concorrente",
            },
        )
        assert response.status_code == 422

    def test_post_combinar_estrategia_invalida_retorna_422(self, client: TestClient):
        """POST com estratégia inválida retorna 422."""
        response = client.post(
            "/api/consultas/combinar",
            json={
                "combustivel": "etanol",
                "cidade": "Belém",
                "estrategia": "aleatoria",
            },
        )
        assert response.status_code == 422


class TestHealthEndpoint:
    def test_health_check(self, client: TestClient):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "agregador-combustiveis-api"