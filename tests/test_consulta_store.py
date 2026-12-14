"""Testes do ConsultaStore em memória."""

from __future__ import annotations

import re
import threading
from datetime import datetime

from src.api.schemas.consulta import ConsultaRequest, ConsultaResponse
from src.api.services.consulta_store import ConsultaStore


def resp(cidade: str = "Belém", combustivel: str = "etanol") -> ConsultaResponse:
    return ConsultaResponse(
        consulta=ConsultaRequest(combustivel=combustivel, cidade=cidade),
        resultados=[],
        indisponiveis=[],
        menor_preco=None,
        tempo_ms=1.0,
    )


def test_salvar_preenche_id_e_criada_em():
    salvo = ConsultaStore().salvar(resp())
    assert re.fullmatch(r"[0-9a-f]{32}", salvo.consulta_id)
    assert salvo.criada_em.endswith("+00:00")
    datetime.fromisoformat(salvo.criada_em)


def test_salvar_nao_altera_o_objeto_original():
    original = resp()
    ConsultaStore().salvar(original)
    assert original.consulta_id is None


def test_obter_devolve_o_salvo():
    store = ConsultaStore()
    salvo = store.salvar(resp())
    assert store.obter(salvo.consulta_id) == salvo


def test_obter_inexistente_devolve_none():
    assert ConsultaStore().obter("nao-existe") is None


def test_ids_sao_unicos():
    store = ConsultaStore()
    ids = {store.salvar(resp()).consulta_id for _ in range(50)}
    assert len(ids) == 50


def test_limite_descarta_a_mais_antiga():
    store = ConsultaStore(max_itens=2)
    a, b, c = (store.salvar(resp()) for _ in range(3))
    assert len(store) == 2
    assert store.obter(a.consulta_id) is None
    assert store.obter(b.consulta_id) is not None
    assert store.obter(c.consulta_id) is not None


def test_listar_normaliza_cidade():
    store = ConsultaStore()
    salvo = store.salvar(resp("Belém"))
    for busca in ("BELEM", " belem ", "Belém"):
        assert [r.consulta_id for r in store.listar(busca, "etanol")] == [salvo.consulta_id]


def test_listar_filtra_por_combustivel():
    store = ConsultaStore()
    store.salvar(resp("Belém", "etanol"))
    assert store.listar("Belém", "diesel_s10") == []


def test_listar_ordem_mais_recente_primeiro():
    store = ConsultaStore()
    a = store.salvar(resp())
    b = store.salvar(resp())
    assert [r.consulta_id for r in store.listar("Belém", "etanol")] == [
        b.consulta_id,
        a.consulta_id,
    ]


def test_descarte_limpa_o_indice():
    store = ConsultaStore(max_itens=1)
    a = store.salvar(resp("Belém"))
    b = store.salvar(resp("Manaus"))
    assert store.listar("Belém", "etanol") == []
    assert [r.consulta_id for r in store.listar("Manaus", "etanol")] == [b.consulta_id]
    assert store.obter(a.consulta_id) is None


def test_threads_simultaneas():
    store = ConsultaStore(max_itens=50)
    erros: list[Exception] = []

    def escrever() -> None:
        try:
            for _ in range(200):
                store.salvar(resp())
        except Exception as e:  # pragma: no cover - só para reportar
            erros.append(e)

    def ler() -> None:
        try:
            for _ in range(200):
                store.listar("Belém", "etanol")
        except Exception as e:  # pragma: no cover
            erros.append(e)

    threads = [threading.Thread(target=escrever) for _ in range(8)]
    threads += [threading.Thread(target=ler) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert erros == []
    assert len(store) == 50
    assert len(store.listar("Belém", "etanol")) == 50
