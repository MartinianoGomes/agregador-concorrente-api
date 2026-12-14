# Simulação de falhas em tempo de execução e registro de eventos — Plano de Implementação

> **Para agentes:** SUB-SKILL OBRIGATÓRIA: use superpowers:subagent-driven-development ou superpowers:executing-plans para executar este plano tarefa a tarefa. Os passos usam checkbox (`- [ ]`).
>
> **Git:** o dono do repositório faz `git add`, `commit` e `push` manualmente. **Nenhum agente deve rodar esses comandos.** Cada tarefa termina num "ponto de controle" (suíte verde), não num commit.

**Goal:** Permitir ligar e desligar atraso artificial e indisponibilidade dos postos durante os testes (por um ponto único no agregador) e registrar eventos estruturados (JSON Lines + memória) que cubram a seção 6.6 do enunciado.

**Architecture:** O posto ganha estado de simulação consultável e alterável (`/admin/simulacao`) e deixa de bloquear o event loop. O agregador faz proxy desse controle em `/api/simulacao`, sem passar por retry nem circuit breaker. Um `RegistroEventos` recebe eventos do `PostoClient`, do `CircuitBreaker`, do `AgregadorService` e do router de simulação, e é lido por `GET /api/eventos`.

**Tech Stack:** Python 3.10+, FastAPI, Pydantic v2, httpx (`MockTransport`, `ASGITransport`), pytest, `asyncio.run` nos testes assíncronos (não há `pytest-asyncio`).

**Spec:** [docs/superpowers/specs/2026-12-14-simulacao-falhas-e-eventos-design.md](../specs/2026-12-14-simulacao-falhas-e-eventos-design.md)

## Global Constraints

- Branch de trabalho: `feature/simulacao-falhas-e-registro-eventos`.
- Sem dependência nova: `requirements.txt` não muda.
- `latencia_ms` entre 0 e 60000 (constante `LATENCIA_MAX_MS = 60000`); `PUT` parcial: só altera os campos enviados; corpo sem nenhum campo → 422.
- `/admin/indisponivel`, `/admin/disponivel`, `--latencia-ms` e o contrato de `/api/consultas/*` não mudam.
- A simulação em `/api/simulacao` **não** passa por retry nem circuit breaker; responde 200 com `ok` por posto; posto inalcançável vira `ok: false`.
- Eventos: ordem do mais recente para o mais antigo; buffer circular de `eventos_memoria_max` (padrão 500); arquivo `eventos_log_path` (padrão `resultados/logs/eventos.jsonl`, vazio desliga o arquivo); `ts` em ISO 8601 UTC.
- Tipos de evento e campos: `tentativa` (`posto`, `tentativa`, `de`, `resultado`, `tempo_ms`, `timeout`, `erro`, `cidade`, `combustivel`); `bloqueada` (`posto`, `erro`); `circuito` (`posto`, `de`, `para`, `falhas_consecutivas`); `consulta` (`consulta_id`, `cidade`, `combustivel`, `estrategia`, `tempo_ms`, `sucessos`, `indisponiveis`, `parcial`); `simulacao` (`posto`, `indisponivel`, `latencia_ms`).
- Erro de escrita do registro nunca propaga; os testes nunca escrevem em `resultados/`.
- Os 106 testes atuais continuam passando.

## Review Focus

1. Posto com latência alta continua respondendo `/health` e `/admin/*` (Task 1).
2. `PUT` parcial não altera o campo omitido; corpo vazio, latência negativa e acima de 60000 dão 422 (Tasks 1 e 4).
3. Um posto inalcançável no `GET`/`PUT /api/simulacao` não derruba a resposta dos outros (Task 4).
4. A simulação funciona com o circuito do posto aberto (Task 4).
5. Falha ao escrever o arquivo de eventos não quebra a consulta nem o registro em memória (Tasks 2 e 3).
6. O buffer circular não passa do máximo; `limite` 0 ou 501 em `/api/eventos` dá 422 (Task 2).
7. `nao_atendida` não conta como resultado parcial no evento `consulta` (Task 3).
8. A suíte não cria nem altera nada em `resultados/` (Task 2).

---

## Mapa de arquivos

| Arquivo | Ação | Responsabilidade |
| --- | --- | --- |
| `src/api/services/posto_http.py` | Modificar | `asyncio.sleep`, `GET`/`PUT /admin/simulacao` |
| `src/api/schemas/consulta.py` | Modificar | Schemas de simulação |
| `src/api/services/eventos.py` | Criar | `RegistroEventos` |
| `src/api/routes/eventos.py` | Criar | `GET /api/eventos` |
| `src/api/routes/simulacao.py` | Criar | `GET`/`PUT /api/simulacao` |
| `src/api/services/resiliencia.py` | Modificar | `ao_mudar` no `CircuitBreaker` |
| `src/api/services/posto_client.py` | Modificar | Eventos, `obter_simulacao`, `aplicar_simulacao` |
| `src/api/services/agregador_service.py` | Modificar | Evento `consulta` |
| `src/api/dependencies.py`, `src/api/main.py`, `src/api/core/config.py` | Modificar | Singleton do registro, routers, settings |
| `tests/conftest.py` | Criar | Isola eventos e settings entre testes |
| `tests/test_posto_http.py`, `tests/test_eventos.py`, `tests/test_eventos_integracao.py`, `tests/test_api_simulacao.py` | Criar | Testes |
| `README.md`, `.env.example` | Modificar | Documentação e parâmetros |

---

### Task 1: Posto — `asyncio.sleep` e `/admin/simulacao`

**Files:**
- Modify: `src/api/services/posto_http.py`, `src/api/schemas/consulta.py`
- Test: `tests/test_posto_http.py` (criar)

**Interfaces:**
- Produces:
  - `schemas.consulta.LATENCIA_MAX_MS = 60000`.
  - `SimulacaoUpdate(indisponivel: Optional[bool] = None, latencia_ms: Optional[int] = Field(None, ge=0, le=LATENCIA_MAX_MS))` com validador: se os dois forem `None`, levanta `ValueError` (vira 422).
  - `SimulacaoPosto(posto: str, indisponivel: bool, latencia_ms: int)`.
  - Rotas do posto: `GET /admin/simulacao -> SimulacaoPosto`; `PUT /admin/simulacao` (corpo `SimulacaoUpdate`) `-> SimulacaoPosto`.
  - `_processar_consulta` passa a ser `async def` e usa `await asyncio.sleep(_latencia_ms / 1000)`; `consultar_get` e `consultar_post` passam a dar `await`.

**Padrão dos testes:** fixture `posto_app(tmp_path)` que escreve um CSV mínimo no formato da ANP (cabeçalho `Municipio;Produto;CNPJ da Revenda;Valor de Venda;Data da Coleta`, `;` como separador, uma linha `BELEM;ETANOL;11.111.111/0001-11;4,99;02/01/2026`) e chama `create_app("A", csv, latencia_ms=0)`. Testes síncronos usam `TestClient(app)`; o teste de não bloqueio usa `httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://posto")` dentro de `asyncio.run`.

- [ ] **Step 1: Escrever os testes**
- `test_simulacao_estado_inicial`: `GET /admin/simulacao` → `{"posto": "A", "indisponivel": false, "latencia_ms": 0}`.
- `test_put_latencia_e_leitura`: `PUT {"latencia_ms": 250}` → 200 e o `GET` devolve `latencia_ms == 250`, `indisponivel == false`.
- `test_put_parcial_nao_altera_o_outro_campo` (Review Focus 2): `PUT {"latencia_ms": 100}`, depois `PUT {"indisponivel": true}` → `latencia_ms` continua 100 e `indisponivel` é `true`.
- `test_put_invalido_422` (Review Focus 2): corpo `{}`, `{"latencia_ms": -1}`, `{"latencia_ms": 60001}` → 422 nos três; e um `GET` depois mostra o estado inalterado.
- `test_indisponivel_responde_status_indisponivel`: `PUT {"indisponivel": true}` e `GET /api/consulta?combustivel=etanol&cidade=Belém` → 200 com `status == "indisponivel"`.
- `test_endpoints_antigos_continuam`: `POST /admin/indisponivel` → `GET /admin/simulacao` mostra `indisponivel == true`; `POST /admin/disponivel` volta a `false`.
- `test_consulta_normal_devolve_preco`: com tudo ligado, a consulta devolve `sucesso` e `preco == 4.99`.
- `test_latencia_nao_bloqueia_health_nem_admin` (Review Focus 1): em `asyncio.run`, definir `latencia_ms=400`; disparar `asyncio.create_task(client.get("/api/consulta", params=...))`; após `await asyncio.sleep(0.05)`, medir `GET /health` e `GET /admin/simulacao`; ambos devem terminar em menos de `0.2` s enquanto a consulta ainda não terminou; depois aguardar a consulta (`elapsed >= 0.4`).

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/Scripts/python -m pytest tests/test_posto_http.py -v`
Expected: FAIL (404 em `/admin/simulacao`; o teste de não bloqueio estoura o limite de 0,2 s).

- [ ] **Step 3: Implementar** os schemas, as duas rotas (logando cada alteração com o nome do posto) e a troca de `time.sleep` por `asyncio.sleep` com `_processar_consulta` assíncrona. Remover o `import time` se ficar sem uso.

- [ ] **Step 4: Rodar a suíte inteira**

Run: `.venv/Scripts/python -m pytest tests/ -q`
Expected: PASS (106 anteriores + os novos).

- [ ] **Ponto de controle:** suíte verde. Não rodar git.

---

### Task 2: `RegistroEventos`, configuração e `GET /api/eventos`

**Files:**
- Create: `src/api/services/eventos.py`, `src/api/routes/eventos.py`, `tests/conftest.py`
- Modify: `src/api/core/config.py`, `src/api/dependencies.py`, `src/api/main.py`, `.env.example`
- Test: `tests/test_eventos.py` (criar)

**Interfaces:**
- Produces:
  - `Settings.eventos_log_path: str = "resultados/logs/eventos.jsonl"` e `Settings.eventos_memoria_max: int = 500`.
  - `class RegistroEventos`: `__init__(self, caminho: Path | None = None, max_memoria: int = 500)`; `registrar(self, tipo: str, **campos) -> dict` (adiciona `ts` e `tipo`, guarda no buffer e, havendo `caminho`, acrescenta uma linha JSON com `ensure_ascii=False`; cria a pasta; usa `threading.Lock`; qualquer exceção de escrita é logada com `log.warning` e engolida; devolve o evento); `recentes(self, posto: str | None = None, tipo: str | None = None, limite: int = 100) -> list[dict]`, do mais recente ao mais antigo.
  - `dependencies.get_registro_eventos() -> RegistroEventos`: singleton do módulo (`_registro_eventos`), com `caminho=Path(settings.eventos_log_path)` ou `None` se a string for vazia.
  - `GET /api/eventos` em `routes/eventos.py` (prefixo `/api/eventos`): parâmetros `posto: str | None`, `tipo: str | None`, `limite: int = Query(100, ge=1, le=500)`; resposta `list[dict[str, Any]]`; incluído em `main.create_app`.
  - `tests/conftest.py`: fixture `autouse` que faz `monkeypatch.setenv("EVENTOS_LOG_PATH", "")`, `get_settings.cache_clear()` antes e depois, e `dependencies._registro_eventos = None` antes e depois.

- [ ] **Step 1: Escrever `tests/test_eventos.py`**
- `test_registrar_adiciona_ts_e_tipo`: evento devolvido tem `tipo`, os campos e `ts` parseável por `datetime.fromisoformat` com fuso UTC.
- `test_recentes_do_mais_novo_para_o_mais_antigo`: três eventos → ordem inversa.
- `test_filtros_por_posto_e_tipo` e `test_limite`.
- `test_buffer_circular_respeita_o_maximo` (Review Focus 6): `max_memoria=3`, 5 eventos → `len(recentes(limite=500)) == 3`, só os 3 últimos.
- `test_escreve_uma_linha_json_por_evento`: com `tmp_path / "sub" / "e.jsonl"` (pasta ainda inexistente), 2 eventos com acento (`"cidade": "Belém"`) → 2 linhas, cada uma `json.loads`-ável, acento preservado.
- `test_sem_caminho_so_memoria`: `caminho=None` não cria arquivo e `recentes` funciona.
- `test_erro_de_escrita_nao_propaga` (Review Focus 5): `caminho` apontando para um **diretório existente** (escrever falha) → `registrar` não levanta e o evento aparece em `recentes`.
- `test_threads_simultaneas`: 6 threads × 100 eventos → sem exceção, e o arquivo tem 600 linhas válidas.
- Endpoint (com `app.dependency_overrides[get_registro_eventos]` apontando para um registro em memória): `test_api_eventos_lista_e_filtra`; `test_api_eventos_limite_invalido_422` (`limite=0` e `limite=501`) (Review Focus 6).
- `test_suite_nao_escreve_em_resultados` (Review Focus 8): `get_settings().eventos_log_path == ""` dentro do teste (a fixture `autouse` funcionou).

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/Scripts/python -m pytest tests/test_eventos.py -v`
Expected: FAIL (`ModuleNotFoundError: src.api.services.eventos`).

- [ ] **Step 3: Implementar** `eventos.py`, as settings, o singleton, o router, o `include_router`, o `conftest.py` e as duas linhas do `.env.example` (`EVENTOS_LOG_PATH=resultados/logs/eventos.jsonl`, `EVENTOS_MEMORIA_MAX=500`, com comentário).

- [ ] **Step 4: Rodar a suíte inteira**

Run: `.venv/Scripts/python -m pytest tests/ -q`
Expected: PASS.

- [ ] **Ponto de controle:** suíte verde; `git status` não mostra nada novo em `resultados/`. Não rodar git.

---

### Task 3: Eventos de tentativa, bloqueio, circuito e consulta

**Files:**
- Modify: `src/api/services/resiliencia.py`, `src/api/services/posto_client.py`, `src/api/services/agregador_service.py`, `src/api/dependencies.py`, `README.md`
- Test: `tests/test_eventos_integracao.py` (criar)

**Interfaces:**
- Consumes: `RegistroEventos.registrar`, `get_registro_eventos` (Task 2).
- Produces:
  - `CircuitBreaker.__init__(..., ao_mudar: Callable[[EstadoCircuito, EstadoCircuito, int], None] | None = None)`; `_mudar` chama `ao_mudar(estado_anterior, novo, falhas_consecutivas)` a cada mudança real de estado.
  - `PostoClient.__init__(..., eventos: RegistroEventos | None = None)`: liga `ao_mudar` de cada breaker a `registrar("circuito", posto, de=<valor>, para=<valor>, falhas_consecutivas)`; em `_make_request` registra `tentativa` a cada tentativa (`erro` é a `mensagem` quando o `status` é `erro`, `timeout` ou `indisponivel`, senão `None`; `timeout` é `True` só no status `timeout`; `tempo_ms` arredondado a 1 casa; `cidade` e `combustivel` da consulta) e `bloqueada` (`erro: "circuito aberto"`) quando o breaker recusa.
  - `criar_posto_client(eventos: RegistroEventos | None = None) -> PostoClient`.
  - `AgregadorService.__init__(self, posto_client, store, eventos: RegistroEventos | None = None)` e `get_agregador_service(posto_client, store, eventos=None)`; depois de `store.salvar`, registra `consulta` com `consulta_id`, `cidade`, `combustivel`, `estrategia`, `tempo_ms`, `sucessos` (int), `indisponiveis` (lista de `{"posto", "status"}`) e `parcial = sucessos > 0 and algum indisponível com status != "nao_atendida"`.
  - `dependencies`: `lifespan`, `get_posto_client` e `get_agregador_service_dep` passam `get_registro_eventos()` adiante.

**Padrão dos testes:** reusar `Posto`, `ok`, `novo_cliente` e `FakeRelogio` de `tests/test_posto_client_resiliencia.py` (importar de lá, ou copiar o mínimo necessário), com `RegistroEventos()` em memória passado ao cliente. Para o serviço, `FakePostoClient` de `tests/test_api_resultados.py`.

- [ ] **Step 1: Escrever os testes**
- `test_tentativa_registra_cada_tentativa`: `ConnectError` sempre, 3 tentativas → 3 eventos `tentativa` com `tentativa` 1, 2, 3, `de == 3`, `resultado == "indisponivel"`, `erro == "Connection refused"`, `timeout is False`, `tempo_ms` numérico, `cidade`/`combustivel` corretos.
- `test_timeout_marca_o_campo_timeout`: `ReadTimeout` → 1 evento com `timeout is True` e `resultado == "timeout"`.
- `test_sucesso_nao_tem_erro`: 200 `sucesso` → `erro is None`, `timeout is False`.
- `test_mudanca_de_circuito_vira_evento`: 3 falhas (sem retry) → um evento `circuito` com `de == "closed"`, `para == "open"`, `falhas_consecutivas == 3`; após avançar o relógio e uma consulta de teste com sucesso → eventos `open → half_open` e `half_open → closed`.
- `test_consulta_bloqueada_vira_evento`: circuito aberto → evento `bloqueada` com `erro == "circuito aberto"` e nenhum `tentativa` novo.
- `test_erro_de_escrita_nao_quebra_a_consulta` (Review Focus 5): registro com `caminho` apontando para um diretório; a consulta ao posto continua devolvendo `sucesso`.
- `test_evento_consulta_com_resultado_completo`: serviço com `FakePostoClient` (A e B `sucesso`, C `nao_atendida`, D `timeout`) → evento `consulta` com `sucessos == 2`, `indisponiveis` contendo C e D, `parcial is True`, `consulta_id` igual ao da resposta.
- `test_nao_atendida_nao_conta_como_parcial` (Review Focus 7): A, B, D `sucesso` e C `nao_atendida` → `parcial is False`.
- `test_todos_indisponiveis_nao_e_parcial`: só `timeout` → `sucessos == 0` e `parcial is False`.
- `test_breaker_sem_callback_continua_igual`: os testes existentes de `tests/test_resiliencia.py` seguem verdes (rodar a suíte).

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/Scripts/python -m pytest tests/test_eventos_integracao.py -v`
Expected: FAIL (`TypeError`: parâmetro `eventos` desconhecido).

- [ ] **Step 3: Implementar** o `ao_mudar`, a gravação de eventos no `PostoClient` e no `AgregadorService`, e a passagem do singleton em `dependencies.py`.

- [ ] **Step 4: Documentar** no `README.md`: seção "Registro de eventos" com a tabela de tipos e campos, uma linha de exemplo do JSONL, `GET /api/eventos?posto=D&tipo=circuito`, e um trecho curto para carregar o arquivo (`pandas.read_json("resultados/logs/eventos.jsonl", lines=True)`), citando que cobre a seção 6.6 do enunciado.

- [ ] **Step 5: Rodar a suíte inteira**

Run: `.venv/Scripts/python -m pytest tests/ -q`
Expected: PASS.

- [ ] **Ponto de controle:** suíte verde. Não rodar git.

---

### Task 4: Proxy de simulação `/api/simulacao`

**Files:**
- Create: `src/api/routes/simulacao.py`
- Modify: `src/api/services/posto_client.py`, `src/api/schemas/consulta.py`, `src/api/main.py`, `README.md`
- Test: `tests/test_api_simulacao.py` (criar)

**Interfaces:**
- Consumes: `PostoClient.postos`, `PostoClient.breakers`, `RegistroEventos`, `get_posto_client`, `get_registro_eventos`.
- Produces:
  - `PostoClient.obter_simulacao(self, posto: PostoConfig) -> dict` e `PostoClient.aplicar_simulacao(self, posto: PostoConfig, indisponivel: bool | None, latencia_ms: int | None) -> dict`. Chamam `GET`/`PUT {posto.url}/admin/simulacao` (o `PUT` só leva os campos não nulos), **sem** retry e **sem** breaker, nunca levantam. Retorno: `{"posto", "ok", "indisponivel", "latencia_ms", "erro"}`; em sucesso `ok=True`, valores vindos do posto e `erro=None`; em falha de rede, resposta não 2xx ou corpo inválido, `ok=False`, `indisponivel=None`, `latencia_ms=None`, `erro=<mensagem curta>`. Exige o cliente iniciado (`RuntimeError` como nas outras chamadas).
  - Schemas: `SimulacaoRequest(postos: list[Literal["A","B","C","D"]] = Field(min_length=1), indisponivel: Optional[bool] = None, latencia_ms: Optional[int] = Field(None, ge=0, le=60000))` com validador de pelo menos um dos dois; `SimulacaoPostoEstado(posto: str, ok: bool, indisponivel: Optional[bool], latencia_ms: Optional[int], erro: Optional[str])`.
  - Rotas (prefixo `/api/simulacao`): `GET ""` → `list[SimulacaoPostoEstado]` dos 4 postos em ordem A..D (consulta em paralelo); `PUT ""` → mesma lista, só dos postos pedidos, sem duplicar e em ordem A..D. Cada posto aplicado com sucesso registra o evento `simulacao` (`posto`, `indisponivel`, `latencia_ms` com os valores devolvidos pelo posto).

**Padrão dos testes:** `PostoClient(config=ResilienciaConfig(), transport=httpx.MockTransport(handler), eventos=RegistroEventos())` com os 4 postos padrão (`http://localhost:6001..6004` → o handler distingue por `request.url.port`), iniciado com `asyncio.run(cliente.__aenter__())`; o handler guarda um dicionário de estado por porta, responde `GET`/`PUT` de `/admin/simulacao` como o posto real e registra as requisições recebidas. App com `dependency_overrides` para `get_posto_client` e `get_registro_eventos`.

- [ ] **Step 1: Escrever os testes**
- `test_get_agrega_os_quatro_postos`: 200, postos `["A","B","C","D"]`, todos `ok`, `indisponivel False`, `latencia_ms 0`.
- `test_get_com_um_posto_inalcancavel` (Review Focus 3): o handler levanta `httpx.ConnectError` para a porta 6003 → C vem `ok False` com `erro` preenchido, os outros três `ok True`, resposta 200.
- `test_put_em_subconjunto_so_chama_esses_postos`: `{"postos": ["B","D"], "latencia_ms": 800}` → só as portas 6002 e 6004 receberam `PUT`; resposta com B e D, `latencia_ms == 800`.
- `test_put_parcial_so_envia_os_campos_informados` (Review Focus 2): `{"postos": ["A"], "indisponivel": true}` → o corpo recebido pelo posto tem só a chave `indisponivel`.
- `test_put_restaura_tudo`: `{"postos": ["A","B","C","D"], "indisponivel": false, "latencia_ms": 0}` → os quatro com `indisponivel False` e `latencia_ms 0`.
- `test_put_ordem_e_duplicados`: `{"postos": ["D","A","A"], ...}` → resposta `["A","D"]`, uma única chamada ao posto A.
- `test_put_invalido_422` (Review Focus 2): `postos` vazio, `postos: ["E"]`, sem `indisponivel` nem `latencia_ms`, `latencia_ms: -1`, `latencia_ms: 60001`.
- `test_put_com_posto_inalcancavel_nao_derruba_os_outros` (Review Focus 3): C levanta `ConnectError` → resposta 200, C `ok False`, os outros `ok True`, e só os `ok` geram evento.
- `test_simulacao_funciona_com_circuito_aberto` (Review Focus 4): abrir o breaker de B (3× `registrar_falha()`), `PUT` em B → `ok True` e o posto recebeu a requisição.
- `test_put_registra_evento_simulacao`: depois de um `PUT` bem-sucedido, `registro.recentes(tipo="simulacao")` tem um evento por posto aplicado.

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/Scripts/python -m pytest tests/test_api_simulacao.py -v`
Expected: FAIL (404: a rota não existe).

- [ ] **Step 3: Implementar** os dois métodos do `PostoClient`, os schemas, o router e o `include_router` em `main.py`.

- [ ] **Step 4: Documentar** no `README.md`: seção "Simulação de falhas em tempo de execução" com `GET /api/simulacao`, `PUT /api/simulacao` (exemplos de atraso, de indisponibilidade e de restauração total) e o roteiro de demonstração do enunciado: consulta normal, latência artificial, interrupção de um posto, resultado parcial, abertura do circuito (`GET /api/postos/estado`), recuperação (`PUT` com `indisponivel: false`, esperar `CB_ESPERA_S`, consultar de novo) e a leitura de `GET /api/eventos` no fim.

- [ ] **Step 5: Verificação final**

Run: `.venv/Scripts/python -m pytest tests/ -q`
Expected: todos PASS, nenhum teste antigo alterado.

Smoke manual (opcional, com os 4 postos HTTP e `python -m src.api.main` no ar): `PUT /api/simulacao` com `latencia_ms: 1500` em D, consultar e ver D lento; `indisponivel: true` em D, consultar 3 vezes e ver `GET /api/postos/estado` mostrar D `open`; restaurar, esperar 10 s, consultar e ver D voltar a `closed`; conferir que `resultados/logs/eventos.jsonl` registrou `simulacao`, `tentativa`, `circuito` e `consulta`.

- [ ] **Ponto de controle:** suíte verde; `git status` mostra só os arquivos do mapa acima. Não rodar `add`/`commit`/`push`: o dono faz.

---

## Auto-revisão

- **Cobertura do design:** correção do `asyncio.sleep` e `/admin/simulacao` (T1); `RegistroEventos`, arquivo, buffer, `GET /api/eventos`, isolamento dos testes (T2); eventos `tentativa`, `bloqueada`, `circuito` e `consulta` (T3); proxy `GET`/`PUT /api/simulacao`, evento `simulacao`, roteiro de demonstração (T4). Ficam de fora, como no design: autenticação, modo 503, reset manual do circuito, adaptar `experimentos/` ao REST.
- **Consistência de tipos:** `SimulacaoUpdate` (posto) e `SimulacaoRequest` (agregador) compartilham `LATENCIA_MAX_MS` e a regra de "pelo menos um campo"; `RegistroEventos.registrar/recentes` (T2) é usado com os mesmos nomes em T3 e T4; o formato `{"posto","ok","indisponivel","latencia_ms","erro"}` é definido em T4 e é o `SimulacaoPostoEstado`.
- **Ordem:** T2 antes de T3 e T4 porque ambas usam o registro; T1 é independente; T3 antes de T4 porque o `PostoClient` ganha o parâmetro `eventos` em T3 e T4 o reutiliza.
