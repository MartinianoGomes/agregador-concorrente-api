# Experimentos REST (Trabalho 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Seis experimentos executáveis contra o backend REST (processos reais), com resultados salvos em `resultados/rest/`.

**Architecture:** Pacote `experimentos/rest/`. Funções puras de análise (`_analise.py`, testadas) + `AmbienteRest` (sobe 4 postos e o backend como subprocessos em 7101–7104 e 7100) + um módulo por experimento + `executar_todos`. O tempo por posto vem dos eventos `tentativa` gravados em JSONL pelo backend, fatiados por consulta.

**Tech Stack:** Python, httpx (síncrono, `httpx.Client`/threads), matplotlib, pytest. Sem dependência nova.

**Spec:** `docs/superpowers/specs/2026-12-14-experimentos-rest-design.md`

## Global Constraints

- Portas: backend 7100, postos A–D 7101–7104. Recusar subir se alguma estiver em uso; encerrar só o que o experimento iniciou (também com Ctrl+C/erro).
- Configuração padrão do backend (timeout 5 s, 3 tentativas, espera 0,2 s, limite 3 falhas, espera do circuito 10 s) gravada em `config` de cada JSON.
- Saídas em `resultados/rest/`: `exp_N_<nome>.json`, `exp_N_<nome>_*.png`, `exp_N_<nome>_tabela.md`; logs de processo/JSONL em `resultados/rest/logs/` (ignorada).
- Padrão: cidade Belém, combustível `gasolina_comum`. Opções `--cidade --combustivel --rodadas --rapido` em todos.
- Única alteração em código existente: `experimentos/_comum.py` (`salvar_json`/`salvar_fig` ganham `pasta` opcional, padrão `RESULTADOS`). Não tocar experimentos TCP nem `src/`.
- Nenhum `git add/commit/push` pelo assistente: cada tarefa termina num "ponto de controle" sem commit.
- Testes: `.venv/Scripts/python -m pytest tests/ -q`.

## Review Focus

- Processo órfão/porta presa após erro ou Ctrl+C no meio de um experimento → `parar()` sempre roda; teste do helper de portas.
- Fatiamento de eventos errado quando o JSONL ainda não existe ou está vazio → helper devolve lista vazia.
- Posto sem evento `tentativa` (circuito aberto) → tempo individual `None`/0, nunca exceção.
- Experimento 3-B: D morto durante a consulta, o backend precisa devolver 200 (PASS/FAIL cobre).
- `--rapido` não pode gravar por cima dos resultados completos sem avisar → grava com sufixo `_rapido` no nome.

---

### Task 1: `_comum` com `pasta` + funções puras de análise

**Files:**
- Modify: `experimentos/_comum.py` (`salvar_json(nome, dados, pasta=RESULTADOS)`, `salvar_fig(fig, nome, pasta=RESULTADOS)`; mkdir da pasta; print relativo à RAIZ)
- Create: `experimentos/rest/__init__.py` (vazio), `experimentos/rest/_analise.py`
- Test: `tests/test_experimentos_rest.py`

**Interfaces:**
- Produces (em `_analise.py`):
  - `eventos_novos(eventos: list[dict], inicio: int) -> list[dict]` — `eventos[inicio:]`.
  - `tempo_por_posto(eventos: list[dict]) -> dict[str, float | None]` — para A–D: soma de `tempo_ms` dos eventos `tipo=="tentativa"` do posto; `None` se não houve tentativa.
  - `tentativas_por_posto(eventos) -> dict[str, int]`.
  - `estado_circuito(eventos: list[dict], posto: str, inicial: str = "closed") -> str` — `para` do último evento `tipo=="circuito"` do posto, senão `inicial`.
  - `transicoes_circuito(eventos, posto) -> list[tuple[str, str]]` — pares `(de, para)` em ordem.
  - `veredito(checks: dict[str, bool]) -> str` — `"PASS"` se todos verdadeiros, senão `"FAIL"`.
  - `portas_ocupadas(portas: Iterable[int]) -> list[int]` — as que aceitam conexão em 127.0.0.1.
  - `ler_jsonl(caminho: Path) -> list[dict]` — `[]` se o arquivo não existe/vazio; ignora linha truncada.

- [ ] **Step 1: Testes que falham** em `tests/test_experimentos_rest.py` (nomes): `test_eventos_novos_fatia`, `test_tempo_por_posto_soma_tentativas` (A com 2 tentativas 100+50 → 150.0; B sem evento → None), `test_tentativas_por_posto`, `test_estado_circuito_ultimo_evento_e_inicial`, `test_transicoes_circuito_em_ordem` (closed→open, open→half_open, half_open→closed), `test_veredito_pass_e_fail`, `test_portas_ocupadas_detecta_socket_aberto` (abre `socket` em porta efêmera, espera que apareça; porta fechada não aparece), `test_ler_jsonl_ausente_vazio_e_truncado`, `test_salvar_json_aceita_pasta` (tmp_path; arquivo criado lá).
- [ ] **Step 2:** `.venv/Scripts/python -m pytest tests/test_experimentos_rest.py -q` → Expected: FAIL (ImportError).
- [ ] **Step 3:** Implementar `_analise.py` e o parâmetro `pasta` em `_comum.py`.
- [ ] **Step 4:** mesmo comando → Expected: todos PASS. Depois a suíte inteira → verde (153 + novos).
- [ ] **Step 5: Ponto de controle** (sem commit).

### Task 2: `AmbienteRest`

**Files:**
- Create: `experimentos/rest/_ambiente.py`
- Modify: `tests/test_experimentos_rest.py` (teste de recusa por porta ocupada)

**Interfaces:**
- Consumes: `portas_ocupadas`, `ler_jsonl` (Task 1); `experimentos._comum` (`RAIZ`, `DATA`, `NOMES_POSTOS`, `HOST`, `validar_dados`).
- Produces:
  - Constantes `PORTA_BACKEND=7100`, `PORTAS_POSTOS={"A":7101,...}`, `PASTA=RESULTADOS/"rest"`, `LOGS_REST=PASTA/"logs"`.
  - `class AmbienteRest(latencia_ms: int = 0, ativos=NOMES_POSTOS, tag="amb", cb_espera_s: float | None = None)` — context manager.
    - Postos: `python -u -m src.api.services.posto_http --nome X --host 127.0.0.1 --porta P --anp data/anp_posto_x.csv --latencia-ms L`.
    - Backend: `python -u -m src.api.main` com env `PORT`, `HOST=127.0.0.1`, `POSTO_A_URL..D_URL=http://127.0.0.1:710x`, `EVENTOS_LOG_PATH=<LOGS_REST>/<tag>_eventos.jsonl` (apagar o arquivo antes), `CB_ESPERA_S` só se informado, `PYTHONIOENCODING=utf-8`, `LOG_LEVEL=WARNING`.
    - Espera `GET /health` (timeout 30 s); falha se o processo morrer; `__exit__`/erro chamam `parar()`.
  - Métodos: `parar_posto(nome)`, `iniciar_posto(nome)` (mesma porta/CSV/latência 0 salvo `self.latencias`), `consultar(cidade, combustivel, estrategia) -> dict` (GET `/api/consultas/combinar`, timeout 40 s), `simular(postos: list[str], indisponivel: bool | None = None, latencia_ms: int | None = None) -> dict` (PUT `/api/simulacao`), `estados() -> dict[str, dict]` (GET `/api/postos/estado`, indexado por posto — conferir o formato real da resposta), `eventos() -> list[dict]` (lê o JSONL), `marca() -> int` (`len(eventos())`), `pid_backend -> int`, `config() -> dict` (valores efetivos de timeout/retry/CB).
  - `consultar_medindo(amb, cidade, combustivel, estrategia) -> tuple[dict, list[dict]]` (função do módulo): `m = amb.marca()`, consulta, devolve `(resposta, eventos_novos(amb.eventos(), m))`.

- [ ] **Step 1: Teste que falha** `test_ambiente_recusa_porta_ocupada`: ocupa a 7100 com um `socket` de escuta (pular o teste se já estiver ocupada), `with AmbienteRest()` → `pytest.raises(RuntimeError, match="7100")`, e nenhum subprocesso foi criado.
- [ ] **Step 2:** rodar o teste → Expected: FAIL (módulo ausente).
- [ ] **Step 3:** Implementar `_ambiente.py` (httpx síncrono; `subprocess.Popen` com logs em `LOGS_REST`; `terminate`+`wait(5)`, `kill` como último recurso).
- [ ] **Step 4:** teste → PASS. **Smoke manual** (script em scratchpad): sobe `AmbienteRest(tag="smoke")`, faz uma consulta com `consultar_medindo`, imprime `tempo_por_posto`, mata D com `parar_posto`, sobe de novo com `iniciar_posto`, sai. Expected: 4 postos com tempo, depois `portas_ocupadas(7100..7104) == []`.
- [ ] **Step 5: Ponto de controle.**

### Task 3: Exp. 1 (normal) e Exp. 2 (latência)

**Files:**
- Create: `experimentos/rest/exp_1_normal.py`, `experimentos/rest/exp_2_latencia.py`, `experimentos/rest/_saida.py`
- Test: `tests/test_experimentos_rest.py`

**Interfaces:**
- `_saida.py`: `nome_saida(base: str, rapido: bool) -> str` (acrescenta `_rapido`), `salvar_tabela_md(nome, titulo, cabecalho, linhas) -> Path` (em `PASTA`), `parser_rest(descricao)` (estende `parser_base` com `--rodadas` e `--rapido`), `salvar_json_rest/salvar_fig_rest` (chamam `_comum` com `pasta=PASTA`).
- Cada `exp_N` expõe `def main(argv=None) -> None` e `def executar(args) -> dict` (devolve `{"nome", "tabela_md"}`).
- Exp. 1: 1 rodada de aquecimento + `--rodadas` (padrão 10; rápido 3) por estratégia; JSON com tempos totais, `tempo_por_posto` por rodada, estatísticas (`estatisticas`), `config`. PNGs: barras tempo por posto e total (seq × conc) e boxplot dos totais.
- Exp. 2: níveis `0,250,500,1000,2000,4000,8000` (rápido: `0,1000,8000`), cenários `so_D` e `todos`, 2 estratégias, 3 rodadas (rápido 1). Cada nível usa `simular` (D ou A–D) em um único ambiente; ao fim do nível, zera a latência. Registra tempo total, resultado completo/parcial e `indisponiveis`. PNGs: tempo × latência por cenário com linha vertical do timeout (5000 ms) e speedup.

- [ ] **Step 1: Teste que falha**: `test_nome_saida_rapido`, `test_salvar_tabela_md_cria_arquivo` (tmp_path via monkeypatch de `PASTA`).
- [ ] **Step 2:** rodar → FAIL. **Step 3:** implementar `_saida.py` e os dois experimentos. **Step 4:** testes → PASS; `python -m experimentos.rest.exp_1_normal --rapido` e `exp_2_latencia --rapido` → Expected: arquivos `*_rapido*` em `resultados/rest/`, portas 7100–7104 livres, e no Exp. 2 o nível 8000 ms de D aparece como parcial (D `indisponivel`/timeout).
- [ ] **Step 5: Ponto de controle.**

### Task 4: Exp. 3 (indisponível) e Exp. 4 (Circuit Breaker)

**Files:**
- Create: `experimentos/rest/exp_3_indisponivel.py`, `experimentos/rest/exp_4_circuit_breaker.py`
- Test: `tests/test_experimentos_rest.py` (checagens puras)

**Interfaces:**
- Exp. 3: para cada estratégia, cenários (A) `simular(["D"], indisponivel=True)`; (B) postos com `latencia_ms=1500`, e uma thread que após 0,5 s chama `parar_posto("D")` enquanto a consulta roda; (C) `simular(["D"], latencia_ms=8000)`. Cada cenário usa ambiente limpo (novo `AmbienteRest`, tag por cenário) para o circuito não contaminar. `checks` por cenário (passados a `veredito`): `http_200`, `tres_postos_ok` (A, B, C `sucesso`), `parcial` (D em `indisponiveis`), `falha_registrada` (há evento `tentativa` de D com `resultado != "sucesso"` ou `timeout`). Função pura `checks_cenario(resp: dict, eventos: list[dict]) -> dict[str, bool]` testada com respostas/eventos sintéticos (inclusive resposta sem D falhando → FAIL).
- Exp. 4: D `indisponivel=True`, 8 consultas concorrentes seguidas; por consulta: `tempo_ms`, status de D, `estado_circuito(eventos_ate_agora, "D")`, tentativas de D. Depois `simular(["D"], indisponivel=False)`, aguarda `cb_espera_s` (ambiente com `cb_espera_s=3` para durar pouco, gravado em `config`) e consulta até D `sucesso`. Função pura `checks_cb(linha_do_tempo: list[dict], transicoes) -> dict[str, bool]`: `abre_na_3a` (primeiro estado `open` ocorre na consulta 3), `bloqueio_rapido` (consultas após abrir < 500 ms e com D "circuito aberto"), `half_open_visto`, `fecha_no_fim`. PNG: tempo × consulta colorindo por estado do circuito.

- [ ] **Step 1: Testes que falham**: `test_checks_cenario_pass`, `test_checks_cenario_fail_sem_indisponivel`, `test_checks_cb_pass`, `test_checks_cb_fail_nao_abre`.
- [ ] **Step 2:** rodar → FAIL. **Step 3:** implementar. **Step 4:** testes → PASS; `exp_3_indisponivel --rapido` e `exp_4_circuit_breaker --rapido` → Expected: todos os cenários PASS e o circuito de D `closed→open→half_open→closed` na saída; portas livres.
- [ ] **Step 5: Ponto de controle.**

### Task 5: Exp. 5 (simultâneas) e Exp. 6 (recuperação)

**Files:**
- Create: `experimentos/rest/exp_5_simultaneas.py`, `experimentos/rest/exp_6_recuperacao.py`
- Test: `tests/test_experimentos_rest.py`

**Interfaces:**
- Exp. 5: `AmbienteRest(latencia_ms=200)`; clientes `1,5,10,20,50` (rápido `1,5,10`), cada um com 5 consultas (rápido 2), via `ThreadPoolExecutor`; ambas as estratégias. Função pura `resumir_clientes(tempos: list[float], duracao_s: float, falhas: int) -> dict` (`media`, `p95`, `vazao_rps = n/duracao_s`, `falhas`) testada. Falha = exceção/HTTP ≠ 200. PNGs: tempo médio, p95 e vazão × clientes.
- Exp. 6: ambiente com `cb_espera_s=3`; `parar_posto("D")`; 3 consultas (circuito abre, parcial); `iniciar_posto("D")` e marca `t0`; consultas a cada 1 s (máx. 60 s) até D `sucesso`; `tempo_recuperacao_s = t_sucesso - t0`. Registra sequência de estados do circuito (`transicoes_circuito`), `pid_backend` antes/depois (`pid_constante: bool`) e `veredito`. PNG: linha do tempo do status de D.
- [ ] **Step 1: Testes que falham**: `test_resumir_clientes_calcula_vazao_e_p95`, `test_resumir_clientes_conta_falhas`.
- [ ] **Step 2:** rodar → FAIL. **Step 3:** implementar. **Step 4:** testes → PASS; `--rapido` de ambos → Expected: Exp. 5 sem falhas; Exp. 6 com `pid_constante: true`, `PASS`, portas livres.
- [ ] **Step 5: Ponto de controle.**

### Task 6: `executar_todos`, resumo, README

**Files:**
- Create: `experimentos/rest/executar_todos.py`
- Modify: `README.md` (seção "Experimentos REST": como rodar, portas, onde ficam os resultados, `--rapido`)
- Modify: `.gitignore` apenas se `resultados/rest/logs/` não estiver coberto (verificar com `git check-ignore`)

**Interfaces:**
- `executar_todos.main(argv=None)`: roda `exp_1..exp_6` em sequência (uma falha não impede os demais; relatada no fim e `sys.exit(1)`), propaga `--cidade/--combustivel/--rapido`, escreve `resultados/rest/RESUMO.md` (título de cada experimento + tabela_md + veredito quando houver). Antes de começar, aborta se `portas_ocupadas(7100..7104)` não for vazio.
- [ ] **Step 1:** Teste `test_executar_todos_aborta_com_porta_ocupada` (porta 7100 aberta por socket → `SystemExit`; pular se a porta já estiver em uso).
- [ ] **Step 2:** rodar → FAIL. **Step 3:** implementar + README. **Step 4:** teste → PASS; `python -m experimentos.rest.executar_todos --rapido` → Expected: exit 0, `RESUMO.md` criado, portas livres.
- [ ] **Step 5: Ponto de controle.**

### Task 7: Execução completa e verificação final

- [ ] **Step 1:** Remover os arquivos `*_rapido*` de `resultados/rest/` (só os criados nesta sessão, conferidos com `ls`).
- [ ] **Step 2:** `python -m experimentos.rest.executar_todos` (~15–20 min, em background) → Expected: exit 0; `exp_1..6` com JSON, PNG e tabela, `RESUMO.md`; vereditos de Exp. 3, 4 e 6 = PASS.
- [ ] **Step 3:** Conferir portas 7100–7104 livres e que não sobrou processo `python` iniciado pelos experimentos.
- [ ] **Step 4:** Suíte completa `.venv/Scripts/python -m pytest tests/ -q` → Expected: verde.
- [ ] **Step 5:** Auto-revisão do diff (sem subagente), resumir achados numéricos ao usuário e entregar texto de commit sem coautoria listando os arquivos (sem `docs/apresentacao.pptx`).
