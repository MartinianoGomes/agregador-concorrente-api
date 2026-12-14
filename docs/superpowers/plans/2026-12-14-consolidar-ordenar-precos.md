# Consolidar e ordenar preços recebidos (issue #7) — Plano de Implementação

> **Para agentes:** SUB-SKILL OBRIGATÓRIA: use superpowers:subagent-driven-development ou superpowers:executing-plans para executar este plano tarefa a tarefa. Os passos usam checkbox (`- [ ]`).
>
> **Git:** o dono do repositório faz `git add`, `commit` e `push` manualmente. **Nenhum agente deve rodar esses comandos.** Cada tarefa termina num "ponto de controle" (suíte verde), não num commit.

**Goal:** Dar a cada consulta da API um `consulta_id`, guardar o resultado consolidado em memória e expô-lo por endpoints de leitura (por id, pivô por posto e índice por cidade/combustível), com uma única função de consolidação.

**Architecture:** `consolidar` vira função pura em `src/protocolo.py`, usada pelo agregador TCP e pelo `AgregadorService`. Um `ConsultaStore` em memória (limitado, thread-safe) guarda as respostas e mantém o índice `(cidade normalizada, combustível)`. Novas rotas em `src/api/routes/consultas.py` leem do store. A consulta continua síncrona.

**Tech Stack:** Python 3.10+, FastAPI, Pydantic v2, pydantic-settings, pytest (sem dependência nova).

**Spec:** [docs/superpowers/specs/2026-12-14-consolidar-ordenar-precos-design.md](../specs/2026-12-14-consolidar-ordenar-precos-design.md)

## Global Constraints

- Branch de trabalho: `feature/agregador-consolidar-ordenar-7`.
- Sem dependência nova: `requirements.txt` não muda.
- `consolidar` fica em `src/protocolo.py`; `src/agregador.py` mantém o nome `consolidar` no módulo.
- Limite padrão do store: `CONSULTAS_MAX = 1000` (setting `consultas_max`), descartando a mais antiga.
- `consulta_id`: `uuid4().hex`. `criada_em`: ISO 8601 em UTC.
- Rota do índice: `GET /api/consultas/indice?cidade=&combustivel=`. Rota por id: `GET /api/consultas/{consulta_id}/resultados`, com `?pivot=posto`.
- Protocolo TCP (`PROTOCOLO.md` v1) e comportamento do agregador TCP não mudam.
- Os testes existentes em `tests/` continuam passando.

## Review Focus

1. Id inexistente ou já descartado pelo limite → `404` (Task 4).
2. Cidade com acento ou caixa diferente (`Belém`, `BELEM`, ` belem `) cai na mesma chave do índice (Tasks 2 e 4).
3. Todos os postos indisponíveis → `resultados` vazio, `menor_preco` `null`, consulta ainda salva e consultável (Tasks 1 e 4).
4. Escrita e leitura simultâneas no store por várias threads sem erro nem estouro do limite (Task 2).
5. Falha dentro de `executar_consulta` → nada é salvo e o `500` atual é mantido (Task 3).
6. `?pivot=` com valor desconhecido → `422` (Task 4).

---

## Mapa de arquivos

| Arquivo | Ação | Responsabilidade |
| --- | --- | --- |
| `src/protocolo.py` | Modificar | Nova `consolidar` (função pura) |
| `src/agregador.py` | Modificar | Importa `consolidar` de `protocolo`, remove a cópia |
| `src/api/services/consulta_store.py` | Criar | `ConsultaStore` em memória + índice |
| `src/api/core/config.py` | Modificar | Setting `consultas_max` |
| `src/api/schemas/consulta.py` | Modificar | `consulta_id`, `criada_em`, `PivotPostoResponse`, `IndiceItem` |
| `src/api/services/agregador_service.py` | Modificar | Usa `consolidar` e o store |
| `src/api/dependencies.py` | Modificar | `get_consulta_store`, injeta no service |
| `src/api/routes/consultas.py` | Modificar | Rotas `/resultados` e `/indice` |
| `tests/test_consolidar.py` | Criar | Testes da consolidação |
| `tests/test_consulta_store.py` | Criar | Testes do store |
| `tests/test_api_resultados.py` | Criar | Testes de API com postos falsos |
| `README.md`, `PROTOCOLO.md` | Modificar | Documentar endpoints e `consulta_id` |

---

### Task 1: Consolidação única

**Files:**
- Modify: `src/protocolo.py`, `src/agregador.py`, `src/api/services/agregador_service.py`
- Test: `tests/test_consolidar.py`

**Interfaces:**
- Produces: `protocolo.consolidar(respostas_brutas: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]`. Devolve `(sucessos_ordenados, indisponiveis, menor_preco)`. `menor_preco` é `{"posto", "preco"}` ou `None`.
- Regras: `sucessos` são as respostas com `status == STATUS_SUCESSO` **e** `preco` não nulo, em ordem crescente de preço, estável (empate mantém a ordem de entrada). Todo o resto, inclusive sucesso sem `preco`, vai para `indisponiveis` na ordem de entrada.

- [ ] **Step 1: Escrever os testes em `tests/test_consolidar.py`**

Testes (usam `from src.protocolo import consolidar`):
- `test_ordena_por_preco_crescente`: entrada B 6.09, A 6.19, D 5.99 → `[d["posto"] for d in sucessos] == ["D", "B", "A"]` e `menor == {"posto": "D", "preco": 5.99}`.
- `test_separa_indisponiveis_na_ordem_de_entrada`: entrada com C `nao_atendida` e D `timeout` → `[d["posto"] for d in indisponiveis] == ["C", "D"]`.
- `test_todos_indisponiveis_menor_none`: só `timeout` → `sucessos == []` e `menor is None`.
- `test_sucesso_sem_preco_vai_para_indisponiveis`: `{"posto": "A", "status": "sucesso"}` → em `indisponiveis`, `menor is None`, sem exceção.
- `test_empate_mantem_ordem_de_entrada`: A e B com 6.0 → `menor["posto"] == "A"`.
- `test_lista_vazia`: `([], [], None)`.
- `test_service_e_tcp_usam_a_mesma_funcao`: `src.agregador.consolidar is src.protocolo.consolidar` e `AgregadorService._consolidar` devolve o mesmo ranking que `consolidar` para a mesma entrada (convertida em `PostoResultado`).

- [ ] **Step 2: Rodar e ver falhar**

Run: `python -m pytest tests/test_consolidar.py -v`
Expected: FAIL (`ImportError: cannot import name 'consolidar' from 'src.protocolo'`).

- [ ] **Step 3: Implementar `consolidar` em `src/protocolo.py`** (seção nova "Consolidação", depois de "Validação"), com a assinatura e as regras acima, usando `sorted` (estável) com chave `r["preco"]`.

- [ ] **Step 4: Trocar a cópia em `src/agregador.py`** — apagar a função `consolidar` local e fazer `consolidar = p.consolidar` (o módulo já importa `protocolo as p`). A chamada em `tratar_cliente` não muda.

- [ ] **Step 5: Reescrever `AgregadorService._consolidar`** em `src/api/services/agregador_service.py` como adaptador fino: `[r.model_dump() for r in respostas_brutas]` → `consolidar` → reconstruir `PostoResultado(**d)` para sucessos e indisponíveis; devolve a mesma tupla de antes (`menor` continua `dict | None`). Sem lógica de ordenação própria.

- [ ] **Step 6: Rodar a suíte inteira**

Run: `python -m pytest tests/ -v`
Expected: PASS, incluindo `tests/test_protocolo.py`, `tests/test_posto.py` e `tests/test_api_consultas.py`.

- [ ] **Ponto de controle:** suíte verde. Não rodar git.

---

### Task 2: `ConsultaStore` em memória com índice

**Files:**
- Create: `src/api/services/consulta_store.py`
- Modify: `src/api/core/config.py` (campo `consultas_max: int = 1000`), `src/api/schemas/consulta.py` (campos `consulta_id`, `criada_em` em `ConsultaResponse`)
- Test: `tests/test_consulta_store.py`

**Interfaces:**
- Consumes: `ConsultaResponse`, `protocolo.normalizar_cidade`.
- Produces:
  - `ConsultaResponse.consulta_id: Optional[str] = None` e `ConsultaResponse.criada_em: Optional[str] = None` (ISO 8601 UTC).
  - `class ConsultaStore: __init__(self, max_itens: int = 1000)`
  - `salvar(self, resp: ConsultaResponse) -> ConsultaResponse`: devolve **cópia** com `consulta_id` (`uuid4().hex`) e `criada_em` preenchidos; guarda a cópia; se passar do limite, descarta a mais antiga e a tira do índice.
  - `obter(self, consulta_id: str) -> ConsultaResponse | None`
  - `listar(self, cidade: str, combustivel: str) -> list[ConsultaResponse]`: da mais recente para a mais antiga; chave `(normalizar_cidade(cidade), combustivel)`.
  - `__len__(self) -> int`
  - Thread-safe com um `threading.Lock`.

- [ ] **Step 1: Escrever os testes em `tests/test_consulta_store.py`**

Helper local `resp(cidade="Belém", combustivel="etanol")` que monta uma `ConsultaResponse` mínima. Testes:
- `test_salvar_preenche_id_e_criada_em`: id com 32 caracteres hex; `criada_em` termina em `+00:00` e é parseável por `datetime.fromisoformat`.
- `test_obter_devolve_o_salvo` e `test_obter_inexistente_devolve_none`.
- `test_ids_sao_unicos`.
- `test_limite_descarta_a_mais_antiga`: store com `max_itens=2`, salva 3 → `len == 2`, `obter(primeiro_id) is None`, os dois últimos existem.
- `test_listar_normaliza_cidade`: salva `Belém`; `listar("BELEM", "etanol")` e `listar(" belem ", "etanol")` encontram.
- `test_listar_filtra_por_combustivel`: `etanol` salvo não aparece em `listar("Belém", "diesel_s10")`.
- `test_listar_ordem_mais_recente_primeiro`.
- `test_descarte_limpa_o_indice`: após descartar a mais antiga, `listar` não a devolve e não há id órfão.
- `test_threads_simultaneas`: 8 threads × 200 `salvar` com `max_itens=50`, mais leituras concorrentes → sem exceção e `len(store) == 50`.

- [ ] **Step 2: Rodar e ver falhar**

Run: `python -m pytest tests/test_consulta_store.py -v`
Expected: FAIL (`ModuleNotFoundError: src.api.services.consulta_store`).

- [ ] **Step 3: Implementar** o schema novo, o setting e `ConsultaStore`. Estrutura: `OrderedDict[str, ConsultaResponse]` para os registros e `dict[tuple[str, str], list[str]]` para o índice; `listar` devolve invertido.

- [ ] **Step 4: Rodar e ver passar**

Run: `python -m pytest tests/test_consulta_store.py tests/test_api_consultas.py -v`
Expected: PASS.

- [ ] **Ponto de controle:** suíte verde. Não rodar git.

---

### Task 3: `consulta_id` nas consultas existentes

**Files:**
- Modify: `src/api/services/agregador_service.py`, `src/api/dependencies.py`
- Test: `tests/test_api_resultados.py` (criar, com as fixtures abaixo)

**Interfaces:**
- Consumes: `ConsultaStore.salvar`, `consolidar`.
- Produces:
  - `AgregadorService.__init__(self, posto_client: PostoClient, store: ConsultaStore)`; `executar_consulta` salva a resposta e devolve a versão com `consulta_id` e `criada_em`.
  - `get_agregador_service(posto_client: PostoClient, store: ConsultaStore) -> AgregadorService`.
  - `dependencies.get_consulta_store() -> ConsultaStore`: instância única do módulo, criada com `get_settings().consultas_max`.
  - `get_agregador_service_dep(posto_client=Depends(get_posto_client), store=Depends(get_consulta_store))`.

**Fixtures em `tests/test_api_resultados.py`** (reusadas pela Task 4):
- `FakePostoClient` com `async consultar_todos(self, combustivel, cidade, concorrente=True) -> list[PostoResultado]` devolvendo o que lhe foi dado no construtor (padrão: A 6.19, B 6.09, C `nao_atendida`, D `timeout`).
- fixture `store` → `ConsultaStore(max_itens=1000)` novo por teste.
- fixture `client(store)` → `TestClient(create_app())` com `app.dependency_overrides[get_posto_client] = lambda: fake` e `app.dependency_overrides[get_consulta_store] = lambda: store`.

- [ ] **Step 1: Escrever os testes**
- `test_get_combinar_devolve_consulta_id`: 200, `consulta_id` com 32 hex, `criada_em` presente, `menor_preco == {"posto": "B", "preco": 6.09}`, ranking `["B", "A"]`.
- `test_post_combinar_devolve_consulta_id`: idem via POST.
- `test_duas_consultas_geram_ids_diferentes`.
- `test_consulta_fica_guardada_no_store`: após o GET, `store.obter(id)` não é `None`.
- `test_falha_no_cliente_nao_salva_nada` (Review Focus 5): cliente falso que levanta `RuntimeError` → resposta `500` e `len(store) == 0`.

- [ ] **Step 2: Rodar e ver falhar**

Run: `python -m pytest tests/test_api_resultados.py -v`
Expected: FAIL (`consulta_id` ausente / `ImportError` de `get_consulta_store`).

- [ ] **Step 3: Implementar** `get_consulta_store`, o novo construtor e a gravação em `executar_consulta` (salvar só depois de consolidar com sucesso).

- [ ] **Step 4: Rodar a suíte inteira**

Run: `python -m pytest tests/ -v`
Expected: PASS.

- [ ] **Ponto de controle:** suíte verde. Não rodar git.

---

### Task 4: Endpoints `/resultados`, pivô por posto e `/indice` + documentação

**Files:**
- Modify: `src/api/schemas/consulta.py`, `src/api/routes/consultas.py`, `README.md`, `PROTOCOLO.md`
- Test: `tests/test_api_resultados.py` (acrescentar)

**Interfaces:**
- Consumes: `ConsultaStore.obter`, `ConsultaStore.listar`, `get_consulta_store`.
- Produces (em `schemas/consulta.py`):
  - `PivotPostoResponse(consulta_id: str, consulta: ConsultaRequest, por_posto: dict[str, PostoResultado], menor_preco: Optional[dict[str, str | float]], criada_em: Optional[str])`. `por_posto` contém **todos** os postos (sucessos e indisponíveis), com chaves em ordem alfabética.
  - `IndiceItem(consulta_id: str, estrategia: str, menor_preco: Optional[dict[str, str | float]], tempo_ms: float, criada_em: Optional[str])`.
- Rotas:
  - `GET /api/consultas/indice` com `cidade: str` (obrigatória, `min_length=1`) e `combustivel: str` (obrigatório, validado contra `COMBUSTIVEIS`, `422` se inválido) → `list[IndiceItem]`, vazia se não houver nada. Declarar **antes** da rota com `{consulta_id}`.
  - `GET /api/consultas/{consulta_id}/resultados` com `pivot: Literal["posto"] | None = None` → `ConsultaResponse` ou `PivotPostoResponse`; `404` se o id não existe; `422` se `pivot` for desconhecido.

- [ ] **Step 1: Escrever os testes** (reusando fixtures da Task 3)
- `test_resultados_devolve_a_consulta_guardada`: faz um GET `/combinar`, depois `/{id}/resultados` → 200 e corpo igual ao da consulta original.
- `test_resultados_id_inexistente_404` (Review Focus 1) e `test_resultados_id_descartado_404`: store com `max_itens=1`, duas consultas, a primeira devolve 404.
- `test_pivot_posto_inclui_todos_os_postos`: `por_posto.keys() == {"A","B","C","D"}`; `por_posto["D"]["status"] == "timeout"`; `por_posto["B"]["preco"] == 6.09`; `menor_preco["posto"] == "B"`.
- `test_pivot_desconhecido_422` (Review Focus 6): `?pivot=cidade` → 422.
- `test_todos_indisponiveis_ainda_consultavel` (Review Focus 3): cliente falso só com `timeout` → `/combinar` 200 com `resultados == []` e `menor_preco is None`; `/resultados` 200 e o pivô tem os 4 postos.
- `test_indice_lista_por_cidade_e_combustivel`: duas consultas `Belém`/`etanol` → `/indice?cidade=belem&combustivel=etanol` devolve 2 itens, mais recente primeiro, cada um com `consulta_id`, `estrategia`, `menor_preco`, `tempo_ms`.
- `test_indice_ignora_acento_e_caixa` (Review Focus 2): `cidade=BELÉM`, `cidade=belem` e `cidade=Belem` devolvem a mesma lista.
- `test_indice_vazio_devolve_lista_vazia`; `test_indice_combustivel_invalido_422`; `test_indice_sem_parametros_422`.
- `test_rota_indice_nao_e_capturada_como_id`: `/api/consultas/indice` nunca responde 404 de id.

- [ ] **Step 2: Rodar e ver falhar**

Run: `python -m pytest tests/test_api_resultados.py -v`
Expected: FAIL (rotas inexistentes, `404`/`405`).

- [ ] **Step 3: Implementar** os dois schemas e as duas rotas. O pivô é montado a partir do `ConsultaResponse` guardado (`resultados + indisponiveis` indexados por `posto`). Reaproveitar o mesmo tratamento `try/except → 500` das rotas atuais só onde houver I/O; leitura do store não precisa.

- [ ] **Step 4: Documentar**
  - `README.md`: na seção "Modo FastAPI", acrescentar exemplos `curl` de `/api/consultas/{id}/resultados`, `?pivot=posto` e `/api/consultas/indice`, e a nota de que o store é em memória e limitado a `CONSULTAS_MAX`. Corrigir de passagem o bloco `src/api` duplicado na árvore do README.
  - `PROTOCOLO.md`: nota curta ao final: a API REST acrescenta `consulta_id` e `criada_em` à resposta; o protocolo TCP v1 não muda.

- [ ] **Step 5: Verificação final**

Run: `python -m pytest tests/ -v`
Expected: todos PASS, sem nenhum teste antigo alterado.

Smoke manual (opcional, com os 4 postos HTTP e `python -m src.api.main` no ar): `curl "http://localhost:8000/api/consultas/combinar?combustivel=etanol&cidade=Belém"`, copiar o `consulta_id` e chamar `/resultados?pivot=posto`.

- [ ] **Ponto de controle:** suíte verde, `git status` mostra só os arquivos do mapa acima. Não rodar `add`/`commit`/`push`: o dono faz.

---

## Auto-revisão

- **Cobertura do design:** consolidação única (T1); store, limite, índice, thread-safety (T2); `consulta_id`/`criada_em` em GET e POST (T3); `/resultados`, pivô, `/indice`, 404, docs (T4). Redis, background e persistência ficaram fora, como no design.
- **Consistência de tipos:** `ConsultaStore.salvar/obter/listar` e `get_consulta_store` definidos em T2/T3 e usados com os mesmos nomes em T3/T4; `PivotPostoResponse` e `IndiceItem` só em T4.
- **Ordem:** T2 antes de T3 porque T3 usa o store; T4 depende de T3 pelas fixtures.
