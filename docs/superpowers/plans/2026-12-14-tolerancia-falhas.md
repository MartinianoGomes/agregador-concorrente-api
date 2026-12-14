# Tolerância a falhas no agregador (issue #14) — Plano de Implementação

> **Para agentes:** SUB-SKILL OBRIGATÓRIA: use superpowers:subagent-driven-development ou superpowers:executing-plans para executar este plano tarefa a tarefa. Os passos usam checkbox (`- [ ]`).
>
> **Git:** o dono do repositório faz `git add`, `commit` e `push` manualmente. **Nenhum agente deve rodar esses comandos.** Cada tarefa termina num "ponto de controle" (suíte verde), não num commit.

**Goal:** Dar ao `PostoClient` timeout, retry para falhas rápidas e um circuit breaker por posto (CLOSED, OPEN, HALF-OPEN), isolando a falha de um posto e expondo o estado dos circuitos em `GET /api/postos/estado`.

**Architecture:** Um módulo novo `resiliencia.py` com `CircuitBreaker` (relógio injetável) e `ResilienciaConfig`. O `PostoClient` ganha um breaker por posto e passa a consultar cada posto por `retry + breaker`, classificando cada tentativa como sucesso, falha repetível, falha sem repetição ou resposta válida. Um router novo lê os estados.

**Tech Stack:** Python 3.10+, FastAPI, httpx (`MockTransport` nos testes), pydantic-settings, pytest, `asyncio.run` nos testes assíncronos (não há `pytest-asyncio`).

**Spec:** [docs/superpowers/specs/2026-12-14-tolerancia-falhas-design.md](../specs/2026-12-14-tolerancia-falhas-design.md)

## Global Constraints

- Branch de trabalho: `feature/agregador-tolerancia-falhas-14`.
- Sem dependência nova: `requirements.txt` não muda.
- Padrões: `retry_tentativas=3` (inclui a primeira), `retry_espera_s=0.2` (dobra a cada espera), `cb_limite_falhas=3`, `cb_espera_s=10.0`; campos de `Settings`, também no `.env.example`.
- **Timeout não é repetido**, mas conta como falha para o breaker.
- Falha repetível: conexão recusada, HTTP 5xx e resposta 200 com `status: "indisponivel"`. Resposta válida (não é falha, não repete): `sucesso`, `nao_atendida`, HTTP 4xx e `erro` de entrada inválida.
- O breaker conta **por consulta ao posto** (depois dos retries), não por tentativa.
- Circuito aberto responde `PostoResultado(status="indisponivel", mensagem="circuito aberto")` sem requisição. Nenhum status novo; `PROTOCOLO.md` não muda.
- Exceção inesperada num posto vira `PostoResultado(status="erro")` daquele posto, conta como falha e não é repetida.
- Rota: `GET /api/postos/estado`, em `src/api/routes/postos.py`.
- Testes determinísticos: `httpx.MockTransport`, relógio falso e `dormir` falso; nenhum `sleep` real e nenhum posto real.
- Os 73 testes atuais continuam passando.

## Review Focus

1. Timeout não repete, mas abre o circuito depois de 3 consultas (Tasks 2 e 3).
2. Posto que levanta exceção inesperada não afeta os outros três, nem em modo sequencial (Task 3).
3. Em HALF-OPEN só uma chamada de teste passa; a segunda é recusada enquanto a primeira está em andamento (Task 1).
4. Falha na chamada de teste reabre o circuito e reinicia a espera (Task 1).
5. Falhas precisam ser consecutivas: um sucesso no meio zera a contagem (Tasks 1 e 3).
6. `nao_atendida` e HTTP 4xx não abrem o circuito, mesmo repetidos (Task 3).
7. `retry_tentativas=1` desliga o retry (Task 2).

---

## Mapa de arquivos

| Arquivo | Ação | Responsabilidade |
| --- | --- | --- |
| `src/api/services/resiliencia.py` | Criar | `EstadoCircuito`, `CircuitBreaker`, `ResilienciaConfig`, `esperas_retry` |
| `src/api/core/config.py` | Modificar | Campos `retry_*` e `cb_*` |
| `src/api/services/posto_client.py` | Modificar | Retry, breaker por posto, isolamento, `estados()` |
| `src/api/schemas/consulta.py` | Modificar | `PostoEstado` |
| `src/api/routes/postos.py` | Criar | `GET /api/postos/estado` |
| `src/api/main.py` | Modificar | Incluir o router `postos` |
| `tests/test_resiliencia.py` | Criar | Breaker e esperas |
| `tests/test_posto_client_resiliencia.py` | Criar | Retry, breaker integrado, isolamento, recuperação |
| `tests/test_api_postos_estado.py` | Criar | Endpoint de estado |
| `README.md`, `.env.example` | Modificar | Documentar parâmetros, estados e endpoint |

---

### Task 1: `CircuitBreaker`, `ResilienciaConfig` e `esperas_retry`

**Files:**
- Create: `src/api/services/resiliencia.py`
- Modify: `src/api/core/config.py`
- Test: `tests/test_resiliencia.py`

**Interfaces:**
- Produces:
  - `class EstadoCircuito(str, Enum)`: `CLOSED = "closed"`, `OPEN = "open"`, `HALF_OPEN = "half_open"`.
  - `@dataclass(frozen=True) class ResilienciaConfig`: `retry_tentativas: int = 3`, `retry_espera_s: float = 0.2`, `cb_limite_falhas: int = 3`, `cb_espera_s: float = 10.0`; `@classmethod from_settings(cls, settings) -> ResilienciaConfig`.
  - `class CircuitBreaker`: `__init__(self, nome: str, limite_falhas: int, espera_abertura_s: float, relogio: Callable[[], float] = time.monotonic)`; `permitir(self) -> bool`; `registrar_sucesso(self) -> None`; `registrar_falha(self) -> None`; `snapshot(self) -> dict` com chaves `estado` (`EstadoCircuito`), `falhas_consecutivas` (`int`), `proxima_tentativa_em_s` (`float | None`).
  - `esperas_retry(tentativas: int, base_s: float) -> list[float]`: `tentativas - 1` valores, `base_s * 2**i`; `[]` se `tentativas <= 1`.
- Regras do breaker:
  - CLOSED: `permitir()` é `True`; `registrar_falha()` incrementa as falhas consecutivas e, ao atingir `limite_falhas`, vai a OPEN guardando o instante; `registrar_sucesso()` zera.
  - OPEN: `permitir()` é `False` até `relogio() - aberto_em >= espera_abertura_s`; a primeira chamada depois disso muda para HALF_OPEN, marca a chamada de teste como em andamento e devolve `True`.
  - HALF_OPEN: `permitir()` devolve `True` só se não houver chamada de teste em andamento (e então a marca); `registrar_sucesso()` → CLOSED com falhas 0; `registrar_falha()` → OPEN, reiniciando o instante de abertura.
  - `snapshot()["proxima_tentativa_em_s"]`: em OPEN, `max(0.0, espera_abertura_s - (relogio() - aberto_em))`; fora de OPEN, `None`.
  - Cada mudança de estado é logada (`log.warning` ao abrir, `log.info` nas demais), com o nome do posto.

- [ ] **Step 1: Escrever `tests/test_resiliencia.py`**

Helper `FakeRelogio` com atributo `t` e `__call__` devolvendo `t`. Fábrica `breaker(limite=3, espera=10.0)`. Testes:
- `test_comeca_closed_e_permite`: `snapshot()["estado"] == EstadoCircuito.CLOSED`, `permitir()` é `True`, falhas 0, proxima `None`.
- `test_abre_ao_atingir_o_limite`: 2 falhas → ainda CLOSED e `permitir()`; 3ª falha → OPEN, `permitir()` é `False`.
- `test_sucesso_zera_falhas_consecutivas` (Review Focus 5): falha, falha, sucesso, falha → CLOSED com `falhas_consecutivas == 1`.
- `test_open_recusa_ate_passar_a_espera`: aberto em `t=0`; em `t=9.9` `permitir()` é `False` e `proxima_tentativa_em_s` ≈ `0.1`; em `t=10.0` `permitir()` é `True`.
- `test_half_open_libera_uma_chamada_de_teste` (Review Focus 3): depois da espera, 1ª `permitir()` `True` e estado HALF_OPEN; 2ª `permitir()` `False`.
- `test_half_open_sucesso_fecha`: teste + `registrar_sucesso()` → CLOSED, falhas 0, `permitir()` `True`.
- `test_half_open_falha_reabre_e_reinicia_a_espera` (Review Focus 4): teste + `registrar_falha()` → OPEN; em `t=10 + 9.9` `permitir()` `False`; em `t=10 + 10` `permitir()` `True`.
- `test_esperas_retry_crescentes`: `esperas_retry(3, 0.2) == [0.2, 0.4]`, `esperas_retry(1, 0.2) == []`, `esperas_retry(4, 1.0) == [1.0, 2.0, 4.0]`.
- `test_config_from_settings_usa_os_campos`: `ResilienciaConfig.from_settings(get_settings())` tem os quatro padrões acima (assume `.env` sem sobrescrita; documentar no teste).

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/Scripts/python -m pytest tests/test_resiliencia.py -v`
Expected: FAIL (`ModuleNotFoundError: src.api.services.resiliencia`).

- [ ] **Step 3: Implementar** `resiliencia.py` e os quatro campos novos em `Settings` (`retry_tentativas: int = 3`, `retry_espera_s: float = 0.2`, `cb_limite_falhas: int = 3`, `cb_espera_s: float = 10.0`, num bloco comentado "Tolerância a falhas").

- [ ] **Step 4: Rodar a suíte inteira**

Run: `.venv/Scripts/python -m pytest tests/ -q`
Expected: PASS (73 anteriores + os novos).

- [ ] **Ponto de controle:** suíte verde. Não rodar git.

---

### Task 2: Classificação das tentativas e retry no `PostoClient`

**Files:**
- Modify: `src/api/services/posto_client.py`
- Test: `tests/test_posto_client_resiliencia.py` (criar)

**Interfaces:**
- Consumes: `ResilienciaConfig`, `esperas_retry` (Task 1).
- Produces:
  - `PostoClient.__init__(self, postos: list[PostoConfig] | None = None, config: ResilienciaConfig | None = None, transport: httpx.AsyncBaseTransport | None = None, relogio: Callable[[], float] = time.monotonic, dormir: Callable[[float], Awaitable[None]] = asyncio.sleep)`. `config=None` usa `ResilienciaConfig.from_settings(get_settings())`. `__aenter__` cria `httpx.AsyncClient(timeout=self.timeout, transport=self._transport)`.
  - Interno: `@dataclass class _Tentativa` com `resultado: PostoResultado`, `falha: bool`, `repetir: bool`, `tempo_ms: float`; `async def _tentar_uma_vez(self, posto, combustivel, cidade) -> _Tentativa` (a lógica atual de `_make_request`, agora devolvendo a classificação).
  - `_make_request(posto, combustivel, cidade) -> PostoResultado` passa a fazer até `config.retry_tentativas` tentativas, chamando `await self._dormir(espera)` entre elas e parando assim que `repetir` for falso ou as tentativas acabarem; devolve o `resultado` da última tentativa.
- Classificação de `_tentar_uma_vez`:

| Situação | `resultado.status` | `falha` | `repetir` |
| --- | --- | --- | --- |
| 2xx, `sucesso` ou `nao_atendida` | o do posto | não | não |
| 2xx, `status == "indisponivel"` | `indisponivel` | sim | sim |
| 2xx, outro `erro` do posto | `erro` | não | não |
| HTTP 5xx | `erro`, mensagem `HTTP <código>` | sim | sim |
| HTTP 4xx | `erro`, mensagem `HTTP <código>` | não | não |
| `httpx.ConnectError` | `indisponivel`, "Connection refused" | sim | sim |
| `httpx.TimeoutException` | `timeout` | sim | **não** |
| outro `httpx.HTTPError`, `ValidationError`, `ValueError` | `erro` | sim | não |

- Cada tentativa loga (`log.info`) posto, `tentativa i/N`, `status` e `tempo_ms`.

**Padrão dos testes** (reusado na Task 3): `rodar(coro)` = `asyncio.run`; `FakeRelogio`; fábrica `novo_cliente(handler, config=None, relogio=None)` que devolve `(cliente, esperas)`, com `PostoClient(postos=[PostoConfig("A", "http://posto-a")], config=config or ResilienciaConfig(), transport=httpx.MockTransport(handler), relogio=relogio, dormir=<async que acrescenta a espera em esperas>)`; o teste usa `async with cliente:` e chama `await cliente._make_request(cliente.postos[0], "etanol", "Belém")`. O `handler` conta as requisições e levanta `httpx.ConnectError("x")`, `httpx.ReadTimeout("x")`, ou devolve `httpx.Response(200, json={"posto": "A", "preco": 6.19, "status": "sucesso"})` etc.

- [ ] **Step 1: Escrever os testes de retry**
- `test_caminho_feliz_uma_requisicao_sem_espera`: 200 `sucesso` → 1 requisição, `esperas == []`, status `sucesso`, preço 6.19.
- `test_conexao_recusada_repete_com_espera_crescente`: sempre `ConnectError` → 3 requisições, `esperas == [0.2, 0.4]`, status `indisponivel`.
- `test_http_5xx_repete`: sempre 503 → 3 requisições, status `erro`, mensagem `"HTTP 503"`.
- `test_recupera_na_segunda_tentativa`: `ConnectError` e depois 200 `sucesso` → 2 requisições, `esperas == [0.2]`, status `sucesso`.
- `test_timeout_nao_repete` (Review Focus 1): `ReadTimeout` → 1 requisição, `esperas == []`, status `timeout`.
- `test_http_4xx_nao_repete`: 422 → 1 requisição, status `erro`.
- `test_nao_atendida_nao_repete`: 200 `nao_atendida` → 1 requisição, status `nao_atendida`.
- `test_indisponivel_simulado_repete`: 200 com `{"posto": "A", "status": "indisponivel"}` → 3 requisições, status `indisponivel`.
- `test_uma_tentativa_desliga_o_retry` (Review Focus 7): `ResilienciaConfig(retry_tentativas=1)` e `ConnectError` → 1 requisição, `esperas == []`.

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/Scripts/python -m pytest tests/test_posto_client_resiliencia.py -v`
Expected: FAIL (`TypeError` do construtor sem `config`/`transport`/`dormir`).

- [ ] **Step 3: Implementar** o novo construtor, `_Tentativa`, `_tentar_uma_vez` (extraindo a lógica atual de `_make_request`, mantendo `_parse_response`) e o laço de retry em `_make_request`, conforme a tabela.

- [ ] **Step 4: Rodar a suíte inteira**

Run: `.venv/Scripts/python -m pytest tests/ -q`
Expected: PASS.

- [ ] **Ponto de controle:** suíte verde. Não rodar git.

---

### Task 3: Circuit breaker por posto, isolamento de falhas e recuperação

**Files:**
- Modify: `src/api/services/posto_client.py`
- Test: `tests/test_posto_client_resiliencia.py` (acrescentar)

**Interfaces:**
- Consumes: `CircuitBreaker`, `_Tentativa`, `_make_request` (Tasks 1 e 2).
- Produces:
  - `PostoClient.breakers: dict[str, CircuitBreaker]`, um por posto, criados no construtor com `config.cb_limite_falhas`, `config.cb_espera_s` e o `relogio` injetado.
  - `PostoClient.estados() -> list[dict]`: na ordem de `self.postos`, `{"posto": nome, **breaker.snapshot()}`.
  - `_make_request` passa a: (1) se `not breaker.permitir()`, devolver `PostoResultado(posto, None, "indisponivel", "circuito aberto")` sem requisição e logar; (2) fazer o retry da Task 2; (3) registrar **uma** vez no breaker o resultado final (`registrar_falha()` se a última tentativa teve `falha`, senão `registrar_sucesso()`); (4) capturar qualquer `Exception` inesperada, logar com traceback, registrar falha e devolver `PostoResultado(status="erro", mensagem=<tipo da exceção>)` sem repetir.
  - `consultar_todos` verifica que o cliente foi iniciado (levanta `RuntimeError` como hoje) **antes** de consultar; nenhum posto pode fazer a consulta inteira levantar, nos modos concorrente e sequencial.

- [ ] **Step 1: Escrever os testes** (mesmo padrão da Task 2; usar `ResilienciaConfig(retry_tentativas=1, cb_limite_falhas=3, cb_espera_s=10.0)` salvo onde indicado)
- `test_circuito_abre_e_para_de_chamar_o_posto`: handler sempre `ConnectError`; 3 consultas falham; na 4ª, o contador de requisições não cresce (continua 3) e o resultado é `indisponivel` com mensagem `"circuito aberto"`; `cliente.breakers["A"].snapshot()["estado"] == EstadoCircuito.OPEN`.
- `test_breaker_conta_por_consulta_nao_por_tentativa`: config padrão (3 tentativas), `ConnectError`; uma consulta faz 3 requisições e o breaker fica CLOSED com `falhas_consecutivas == 1`.
- `test_timeout_abre_o_circuito` (Review Focus 1): 3 consultas com `ReadTimeout` (1 requisição cada) → OPEN.
- `test_resposta_valida_nao_abre_o_circuito` (Review Focus 6): 10 consultas com `nao_atendida` e 10 com HTTP 422 → breaker CLOSED, `falhas_consecutivas == 0`.
- `test_sucesso_no_meio_zera_a_contagem` (Review Focus 5): falha, falha, sucesso, falha → CLOSED com `falhas_consecutivas == 1`.
- `test_recuperacao_sem_reiniciar`: abre o circuito com falhas; o handler passa a responder 200 `sucesso`; sem avançar o relógio, a consulta ainda devolve `"circuito aberto"` sem requisição; com `relogio.t = 10`, a consulta seguinte chama o posto (HALF-OPEN), devolve `sucesso` e o breaker fica CLOSED; a consulta depois disso também passa.
- `test_half_open_com_falha_reabre`: depois da espera, a chamada de teste falha → OPEN de novo e a consulta seguinte, sem avançar o relógio, devolve `"circuito aberto"`.
- `test_excecao_inesperada_vira_erro_do_posto`: handler levanta `RuntimeError("boom")` → resultado `erro` com mensagem contendo `RuntimeError`, 1 requisição (sem retry), breaker com `falhas_consecutivas == 1`.
- `test_um_posto_com_excecao_nao_afeta_os_outros` (Review Focus 2): `PostoClient` com 4 postos `A..D` (`http://posto-a` etc.); o handler levanta `RuntimeError` para o host `posto-a` e responde `sucesso` para os demais; `consultar_todos(..., concorrente=True)` e `concorrente=False` devolvem 4 resultados, A com `erro` e B, C, D com `sucesso`.
- `test_estados_lista_todos_os_postos_em_ordem`: `[e["posto"] for e in cliente.estados()] == ["A", "B", "C", "D"]` e todos `closed`.

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/Scripts/python -m pytest tests/test_posto_client_resiliencia.py -v`
Expected: FAIL (`AttributeError: ... 'breakers'`).

- [ ] **Step 3: Implementar** `breakers`, `estados()`, a integração em `_make_request` e a verificação de inicialização em `consultar_todos`, conforme as regras acima.

- [ ] **Step 4: Rodar a suíte inteira**

Run: `.venv/Scripts/python -m pytest tests/ -q`
Expected: PASS.

- [ ] **Ponto de controle:** suíte verde. Não rodar git.

---

### Task 4: Endpoint `GET /api/postos/estado` e documentação

**Files:**
- Create: `src/api/routes/postos.py`
- Modify: `src/api/schemas/consulta.py`, `src/api/main.py`, `README.md`, `.env.example`
- Test: `tests/test_api_postos_estado.py` (criar)

**Interfaces:**
- Consumes: `PostoClient.estados()`, `PostoClient.breakers`, `get_posto_client`.
- Produces:
  - `schemas.consulta.PostoEstado(posto: str, estado: Literal["closed", "open", "half_open"], falhas_consecutivas: int, proxima_tentativa_em_s: Optional[float])`.
  - `routes/postos.py`: `router = APIRouter(prefix="/api/postos", tags=["postos"])` com `GET /estado` → `list[PostoEstado]`, usando `Depends(get_posto_client)` e `estados()`.
  - `main.create_app` inclui o router.

**Padrão dos testes:** `app = create_app()`; `app.dependency_overrides[get_posto_client] = lambda: cliente` com `cliente = PostoClient(relogio=FakeRelogio(), config=ResilienciaConfig())` **sem** entrar no `async with` (o endpoint só lê estado, não usa a rede).

- [ ] **Step 1: Escrever os testes**
- `test_estado_inicial_lista_os_quatro_postos_fechados`: 200; `[i["posto"] for i in itens] == ["A","B","C","D"]`; todos `estado == "closed"`, `falhas_consecutivas == 0`, `proxima_tentativa_em_s is None`.
- `test_estado_mostra_circuito_aberto_e_tempo_restante`: chamar `cliente.breakers["B"].registrar_falha()` 3 vezes; B vem `"open"` com `falhas_consecutivas == 3` e `proxima_tentativa_em_s == 10.0`; os demais seguem `"closed"`.
- `test_estado_acompanha_a_recuperacao`: abrir B; avançar o relógio em 10 s; `cliente.breakers["B"].permitir()` seguido de `registrar_sucesso()`; o endpoint volta a mostrar B `"closed"`.
- `test_estado_com_circuito_em_half_open`: abrir B, avançar 10 s, `permitir()` (entra em HALF-OPEN); o endpoint mostra B `"half_open"`.

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/Scripts/python -m pytest tests/test_api_postos_estado.py -v`
Expected: FAIL (404: a rota não existe).

- [ ] **Step 3: Implementar** `PostoEstado`, o router e o `include_router` em `main.py`.

- [ ] **Step 4: Documentar**
- `README.md`: seção "Tolerância a falhas" no "Modo FastAPI" com a tabela de parâmetros, a descrição dos três estados do circuito, o que é falha e o que repete, e o `curl http://localhost:8000/api/postos/estado`. Incluir um roteiro de demonstração: derrubar um posto com `POST /admin/indisponivel`, consultar até o circuito abrir, conferir o estado e restaurar com `POST /admin/disponivel`.
- `.env.example`: `RETRY_TENTATIVAS=3`, `RETRY_ESPERA_S=0.2`, `CB_LIMITE_FALHAS=3`, `CB_ESPERA_S=10.0`, com comentário.

- [ ] **Step 5: Verificação final**

Run: `.venv/Scripts/python -m pytest tests/ -q`
Expected: todos PASS, nenhum teste antigo alterado.

Smoke manual (opcional, com os 4 postos HTTP e `python -m src.api.main` no ar): marcar o posto D como indisponível, consultar 3 vezes, ver `GET /api/postos/estado` mostrar D `open`, restaurar D com `POST /admin/disponivel`, esperar 10 s, consultar de novo e ver D voltar a `closed`.

- [ ] **Ponto de controle:** suíte verde; `git status` mostra só os arquivos do mapa acima. Não rodar `add`/`commit`/`push`: o dono faz.

---

## Auto-revisão

- **Cobertura do design:** timeout mantido e coberto (T2); retry com espera crescente (T1, T2); breaker com os três estados (T1) integrado por posto (T3); isolamento (T3); logs de tentativa, tempo e estado (T1, T2, T3); recuperação sem reiniciar (T3, smoke da T4); endpoint de estado e README (T4). Fora, como no design: retry em timeout, reset manual, persistência, breaker no TCP, dependência nova.
- **Consistência de tipos:** `ResilienciaConfig`, `CircuitBreaker.snapshot()` (chaves `estado`, `falhas_consecutivas`, `proxima_tentativa_em_s`), `PostoClient.breakers` e `estados()` são definidos em T1/T3 e usados com os mesmos nomes em T3/T4. `PostoEstado.estado` usa os valores `"closed"`, `"open"`, `"half_open"` de `EstadoCircuito`.
- **Ordem:** T2 antes de T3 porque o breaker registra o resultado final do laço de retry; T4 só lê o que T3 expõe.
