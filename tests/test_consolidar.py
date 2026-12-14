"""Testes da consolidação única de respostas dos postos."""

from __future__ import annotations

import src.agregador as agregador
import src.protocolo as protocolo
from src.api.schemas.consulta import PostoResultado
from src.api.services.agregador_service import AgregadorService
from src.protocolo import consolidar


def _ok(posto: str, preco: float) -> dict:
    return {"posto": posto, "preco": preco, "status": "sucesso"}


def _falha(posto: str, status: str) -> dict:
    return {"posto": posto, "status": status}


def test_ordena_por_preco_crescente():
    sucessos, _, menor = consolidar([_ok("B", 6.09), _ok("A", 6.19), _ok("D", 5.99)])
    assert [r["posto"] for r in sucessos] == ["D", "B", "A"]
    assert menor == {"posto": "D", "preco": 5.99}


def test_separa_indisponiveis_na_ordem_de_entrada():
    _, indisponiveis, _ = consolidar(
        [_ok("A", 6.0), _falha("C", "nao_atendida"), _ok("B", 6.1), _falha("D", "timeout")]
    )
    assert [r["posto"] for r in indisponiveis] == ["C", "D"]


def test_todos_indisponiveis_menor_none():
    sucessos, indisponiveis, menor = consolidar([_falha("A", "timeout"), _falha("B", "erro")])
    assert sucessos == []
    assert len(indisponiveis) == 2
    assert menor is None


def test_sucesso_sem_preco_vai_para_indisponiveis():
    sucessos, indisponiveis, menor = consolidar([{"posto": "A", "status": "sucesso"}])
    assert sucessos == []
    assert [r["posto"] for r in indisponiveis] == ["A"]
    assert menor is None


def test_empate_mantem_ordem_de_entrada():
    sucessos, _, menor = consolidar([_ok("A", 6.0), _ok("B", 6.0)])
    assert [r["posto"] for r in sucessos] == ["A", "B"]
    assert menor["posto"] == "A"


def test_lista_vazia():
    assert consolidar([]) == ([], [], None)


def test_service_e_tcp_usam_a_mesma_funcao():
    assert agregador.consolidar is protocolo.consolidar

    brutas = [
        PostoResultado(posto="B", preco=6.09, status="sucesso"),
        PostoResultado(posto="A", preco=6.19, status="sucesso"),
        PostoResultado(posto="C", preco=None, status="nao_atendida"),
    ]
    service = AgregadorService(posto_client=None, store=None)  # _consolidar não usa nenhum dos dois
    sucessos, indisponiveis, menor = service._consolidar(brutas)

    esperado_s, esperado_i, esperado_m = consolidar([r.model_dump() for r in brutas])
    assert [r.posto for r in sucessos] == [d["posto"] for d in esperado_s]
    assert [r.posto for r in indisponiveis] == [d["posto"] for d in esperado_i]
    assert menor == esperado_m
