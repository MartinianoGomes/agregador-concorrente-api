"""Testes do RegistroEventos e de GET /api/eventos."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.core.config import get_settings
from src.api.dependencies import get_registro_eventos
from src.api.main import create_app
from src.api.services.eventos import RegistroEventos


def test_registrar_adiciona_ts_e_tipo():
    evento = RegistroEventos().registrar("tentativa", posto="A", tempo_ms=12.5)
    assert evento["tipo"] == "tentativa"
    assert evento["posto"] == "A"
    assert datetime.fromisoformat(evento["ts"]).utcoffset().total_seconds() == 0


def test_recentes_do_mais_novo_para_o_mais_antigo():
    registro = RegistroEventos()
    for i in range(3):
        registro.registrar("tentativa", posto="A", n=i)
    assert [e["n"] for e in registro.recentes()] == [2, 1, 0]


def test_filtros_por_posto_e_tipo_e_limite():
    registro = RegistroEventos()
    registro.registrar("tentativa", posto="A")
    registro.registrar("circuito", posto="A")
    registro.registrar("tentativa", posto="B")
    registro.registrar("tentativa", posto="A")
    assert len(registro.recentes(posto="A")) == 3
    assert len(registro.recentes(tipo="circuito")) == 1
    assert [e["posto"] for e in registro.recentes(posto="A", tipo="tentativa")] == ["A", "A"]
    assert len(registro.recentes(limite=2)) == 2


def test_buffer_circular_respeita_o_maximo():
    registro = RegistroEventos(max_memoria=3)
    for i in range(5):
        registro.registrar("tentativa", n=i)
    recentes = registro.recentes(limite=500)
    assert len(recentes) == 3
    assert [e["n"] for e in recentes] == [4, 3, 2]


def test_escreve_uma_linha_json_por_evento(tmp_path: Path):
    caminho = tmp_path / "sub" / "eventos.jsonl"  # a pasta ainda não existe
    registro = RegistroEventos(caminho)
    registro.registrar("consulta", cidade="Belém")
    registro.registrar("consulta", cidade="Manaus")
    linhas = caminho.read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 2
    assert json.loads(linhas[0])["cidade"] == "Belém"
    assert json.loads(linhas[1])["cidade"] == "Manaus"


def test_sem_caminho_so_memoria(tmp_path: Path):
    registro = RegistroEventos(None)
    registro.registrar("tentativa", posto="A")
    assert len(registro.recentes()) == 1
    assert list(tmp_path.iterdir()) == []


def test_erro_de_escrita_nao_propaga(tmp_path: Path):
    # O caminho é um diretório existente: abrir para escrita falha.
    registro = RegistroEventos(tmp_path)
    evento = registro.registrar("tentativa", posto="A")
    assert evento["posto"] == "A"
    assert len(registro.recentes()) == 1


def test_threads_simultaneas(tmp_path: Path):
    caminho = tmp_path / "eventos.jsonl"
    registro = RegistroEventos(caminho, max_memoria=1000)
    erros: list[Exception] = []

    def escrever() -> None:
        try:
            for i in range(100):
                registro.registrar("tentativa", posto="A", n=i)
        except Exception as e:  # pragma: no cover
            erros.append(e)

    threads = [threading.Thread(target=escrever) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert erros == []
    linhas = caminho.read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 600
    assert all(json.loads(linha)["tipo"] == "tentativa" for linha in linhas)


@pytest.fixture
def client_eventos() -> tuple[TestClient, RegistroEventos]:
    registro = RegistroEventos()
    app = create_app()
    app.dependency_overrides[get_registro_eventos] = lambda: registro
    return TestClient(app), registro


def test_api_eventos_lista_e_filtra(client_eventos):
    client, registro = client_eventos
    registro.registrar("tentativa", posto="A")
    registro.registrar("circuito", posto="D")
    registro.registrar("tentativa", posto="D")

    todos = client.get("/api/eventos").json()
    assert [e["posto"] for e in todos] == ["D", "D", "A"]  # mais recente primeiro
    assert [e["tipo"] for e in client.get("/api/eventos", params={"posto": "D"}).json()] == [
        "tentativa",
        "circuito",
    ]
    assert len(client.get("/api/eventos", params={"tipo": "circuito"}).json()) == 1
    assert len(client.get("/api/eventos", params={"limite": 1}).json()) == 1


@pytest.mark.parametrize("limite", [0, 501])
def test_api_eventos_limite_invalido_422(client_eventos, limite: int):
    client, _ = client_eventos
    assert client.get("/api/eventos", params={"limite": limite}).status_code == 422


def test_suite_nao_escreve_em_resultados():
    assert get_settings().eventos_log_path == ""
