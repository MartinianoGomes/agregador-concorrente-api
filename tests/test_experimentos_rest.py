"""Testes das partes puras dos experimentos REST (sem subir processos)."""

import json
import socket

import pytest

from experimentos import _comum
from experimentos.rest import _analise as an


def _t(posto, ms, **kw):
    return {"tipo": "tentativa", "posto": posto, "tempo_ms": ms, **kw}


def _c(posto, de, para):
    return {"tipo": "circuito", "posto": posto, "de": de, "para": para}


def test_eventos_novos_fatia():
    assert an.eventos_novos([1, 2, 3], 1) == [2, 3]
    assert an.eventos_novos([1], 5) == []


def test_tempo_por_posto_soma_tentativas():
    r = an.tempo_por_posto([_t("A", 100), _t("A", 50), _t("C", 7), {"tipo": "consulta"}])
    assert r["A"] == 150.0
    assert r["C"] == 7.0
    assert r["B"] is None and r["D"] is None


def test_tentativas_por_posto():
    r = an.tentativas_por_posto([_t("A", 1), _t("A", 1), _t("D", 1)])
    assert r == {"A": 2, "B": 0, "C": 0, "D": 1}


def test_estado_circuito_ultimo_evento_e_inicial():
    ev = [_c("D", "closed", "open"), _c("A", "closed", "open"), _c("D", "open", "half_open")]
    assert an.estado_circuito(ev, "D") == "half_open"
    assert an.estado_circuito(ev, "B") == "closed"
    assert an.estado_circuito([], "D", inicial="x") == "x"


def test_transicoes_circuito_em_ordem():
    ev = [_c("D", "closed", "open"), _c("D", "open", "half_open"), _c("D", "half_open", "closed")]
    assert an.transicoes_circuito(ev, "D") == [
        ("closed", "open"),
        ("open", "half_open"),
        ("half_open", "closed"),
    ]


def test_veredito_pass_e_fail():
    assert an.veredito({"a": True, "b": True}) == "PASS"
    assert an.veredito({"a": True, "b": False}) == "FAIL"


def test_portas_ocupadas_detecta_socket_aberto():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    porta = srv.getsockname()[1]
    try:
        assert an.portas_ocupadas([porta]) == [porta]
    finally:
        srv.close()
    assert an.portas_ocupadas([porta]) == []


def test_ler_jsonl_ausente_vazio_e_truncado(tmp_path):
    assert an.ler_jsonl(tmp_path / "nao_existe.jsonl") == []
    vazio = tmp_path / "v.jsonl"
    vazio.write_text("", encoding="utf-8")
    assert an.ler_jsonl(vazio) == []
    f = tmp_path / "t.jsonl"
    f.write_text(json.dumps({"a": 1}) + "\n" + '{"b": ', encoding="utf-8")
    assert an.ler_jsonl(f) == [{"a": 1}]


def test_salvar_json_aceita_pasta(tmp_path):
    destino = tmp_path / "sub"
    caminho = _comum.salvar_json("x", {"k": 1}, pasta=destino)
    assert caminho == destino / "x.json"
    assert json.loads(caminho.read_text(encoding="utf-8"))["k"] == 1


def test_ambiente_recusa_porta_ocupada():
    from experimentos.rest import _ambiente as amb

    srv = socket.socket()
    try:
        srv.bind(("127.0.0.1", amb.PORTA_BACKEND))
    except OSError:
        srv.close()
        pytest.skip("porta 7100 já em uso")
    srv.listen()
    try:
        with pytest.raises(RuntimeError, match="7100"):
            with amb.AmbienteRest(tag="teste_porta"):
                pass
    finally:
        srv.close()


def test_nome_saida_rapido():
    from experimentos.rest import _saida

    assert _saida.nome_saida("exp_1_normal", False) == "exp_1_normal"
    assert _saida.nome_saida("exp_1_normal", True) == "exp_1_normal_rapido"


def test_salvar_tabela_md_cria_arquivo(tmp_path, monkeypatch):
    from experimentos.rest import _saida

    monkeypatch.setattr(_saida, "PASTA", tmp_path)
    caminho = _saida.salvar_tabela_md("exp_x", "Título", ["a", "b"], [[1, 2]])
    texto = caminho.read_text(encoding="utf-8")
    assert caminho == tmp_path / "exp_x_tabela.md"
    assert "# Título" in texto and "| a | b |" in texto and "| 1 | 2 |" in texto


def _resp_parcial():
    ok = lambda n: {"posto": n, "status": "sucesso", "preco": 6.0}
    return {
        "resultados": [ok("A"), ok("B"), ok("C")],
        "indisponiveis": [{"posto": "D", "status": "indisponivel", "mensagem": "x"}],
    }


def test_checks_cenario_pass():
    from experimentos.rest import exp_3_indisponivel as e3

    ev = [{"tipo": "tentativa", "posto": "D", "resultado": "indisponivel"}]
    checks = e3.checks_cenario(_resp_parcial(), ev)
    assert an.veredito(checks) == "PASS"
    assert set(checks) == {"http_200", "tres_postos_ok", "parcial", "falha_registrada"}


def test_checks_cenario_fail_sem_indisponivel_e_sem_resposta():
    from experimentos.rest import exp_3_indisponivel as e3

    completo = _resp_parcial()
    completo["indisponiveis"] = []
    completo["resultados"].append({"posto": "D", "status": "sucesso", "preco": 6.0})
    assert an.veredito(e3.checks_cenario(completo, [])) == "FAIL"
    assert e3.checks_cenario(None, [])["http_200"] is False


def _linha(i, tempo, estado, msg=None):
    return {"consulta": i, "tempo_ms": tempo, "estado_circuito": estado, "mensagem_D": msg}


def test_checks_cb_pass():
    from experimentos.rest import exp_4_circuit_breaker as e4

    linha = [
        _linha(1, 650, "closed"), _linha(2, 640, "closed"), _linha(3, 660, "open"),
        _linha(4, 20, "open", "circuito aberto"), _linha(5, 18, "open", "circuito aberto"),
        {**_linha(6, 70, "closed"), "status_D": "sucesso"},  # D recuperado não conta como bloqueio
    ]
    trans = [("closed", "open"), ("open", "half_open"), ("half_open", "closed")]
    checks = e4.checks_cb(linha, trans)
    assert an.veredito(checks) == "PASS"


def test_checks_cb_fail_nao_abre():
    from experimentos.rest import exp_4_circuit_breaker as e4

    linha = [_linha(i, 650, "closed") for i in range(1, 6)]
    checks = e4.checks_cb(linha, [])
    assert checks["abre_na_3a"] is False
    assert an.veredito(checks) == "FAIL"


def test_resumir_clientes_calcula_vazao_e_p95():
    from experimentos.rest import exp_5_simultaneas as e5

    r = e5.resumir_clientes([100.0] * 19 + [500.0], duracao_s=2.0, falhas=0)
    assert r["vazao_rps"] == 10.0
    assert r["media"] == 120.0
    assert r["p95"] == 100.0 and r["max"] == 500.0
    assert r["falhas"] == 0


def test_resumir_clientes_conta_falhas():
    from experimentos.rest import exp_5_simultaneas as e5

    r = e5.resumir_clientes([100.0, 100.0], duracao_s=1.0, falhas=3)
    assert r["falhas"] == 3 and r["n"] == 2
    assert e5.resumir_clientes([], duracao_s=1.0, falhas=2)["vazao_rps"] == 0.0


def test_executar_todos_aborta_com_porta_ocupada():
    from experimentos.rest import executar_todos as et

    srv = socket.socket()
    try:
        srv.bind(("127.0.0.1", 7100))
    except OSError:
        srv.close()
        pytest.skip("porta 7100 já em uso")
    srv.listen()
    try:
        with pytest.raises(SystemExit):
            et.main(["--rapido"])
    finally:
        srv.close()
