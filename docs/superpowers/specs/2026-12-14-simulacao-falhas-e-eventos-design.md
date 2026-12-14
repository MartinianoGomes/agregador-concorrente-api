# Design: Simulação de falhas em tempo de execução e registro estruturado de eventos

Branch: `feature/simulacao-falhas-e-registro-eventos`

Responde às seções 4.3, 6.6 e 7 do enunciado do Trabalho 2 e à demonstração
obrigatória de latência artificial, interrupção e recuperação de um serviço.

## Intenção

1. **Simulação:** hoje o atraso artificial só se define ao subir o posto
   (`--latencia-ms`) e a indisponibilidade só tem um par de endpoints em cada
   posto. O enunciado pede ligar e desligar essas condições **durante os testes**.
   O frontend (e os experimentos) precisam de um ponto único, no agregador, para
   fazer isso sem conhecer as portas dos postos.
2. **Registro:** o log do backend vai só para o stdout, em texto. O §6.6 pede
   registros que permitam **analisar** o comportamento nos experimentos.

## Objetivos

- Corrigir o `time.sleep` dentro da rota `async` do posto (trava o event loop do
  posto inteiro, inclusive as chamadas de `/admin`) usando `asyncio.sleep`.
- Posto: `GET /admin/simulacao` e `PUT /admin/simulacao` (`indisponivel`, `latencia_ms`),
  mantendo `/admin/indisponivel` e `/admin/disponivel`.
- Agregador: `GET /api/simulacao` e `PUT /api/simulacao` (proxy para os postos).
- Registro de eventos em JSON Lines (um arquivo) e em memória, com
  `GET /api/eventos`.
- Eventos cobrem todos os campos do §6.6: serviço, data e hora, tempo de resposta,
  timeout, erro de comunicação, tentativa de recuperação, situação de disponibilidade.

## Não objetivos

- Autenticação nos endpoints de admin e de simulação (ficam abertos, como hoje).
- Modo "responder HTTP 503" na simulação (o `indisponivel` segue respondendo 200
  com `status: "indisponivel"`, que o backend já trata).
- Reset manual do circuit breaker (a recuperação é pelo HALF-OPEN).
- Adaptar os scripts de `experimentos/` ao REST e criar os experimentos 4 e 6
  (trabalho seguinte; o JSONL já serve de insumo).
- Rotação de arquivo de log, SQLite, envio a serviço externo.

## Anti-objetivos

- O registro de eventos nunca pode derrubar ou atrasar visivelmente uma consulta
  (erro de escrita em arquivo é logado e ignorado).
- Os testes não podem escrever em `resultados/`.
- Mudar o comportamento atual de `/admin/indisponivel`, `/admin/disponivel`,
  `--latencia-ms` ou do contrato de `/api/consultas/*`.

## Restrições

- Sem dependência nova (`requirements.txt` não muda).
- Configuração via `Settings` / `.env`.
- Os 106 testes atuais continuam passando.
- Nenhum `git add`, `commit` ou `push` feito pelo assistente.

## Abordagens consideradas

**Simulação.** (1) Estado nos postos + proxy no agregador: ESCOLHIDA, funciona
entre consultas, serve ao frontend e aos experimentos. (2) Só nos postos: o
frontend teria de conhecer 4 portas. (3) Parâmetro por requisição: não fica ligado
entre consultas, não atende o §7 nem os experimentos com várias requisições.

**Registro.** (1) JSON Lines em arquivo + buffer em memória: ESCOLHIDA, fácil de
carregar com pandas e de servir ao painel do frontend. (2) Logging do Python com
formatador JSON: mistura eventos com mensagens soltas. (3) SQLite: mais
maquinário do que o trabalho precisa.

## Design

### 1. Posto (`src/api/services/posto_http.py`)
- `_processar_consulta` vira `async` e usa `await asyncio.sleep(_latencia_ms / 1000)`.
- Schemas novos (em `schemas/consulta.py`): `SimulacaoUpdate(indisponivel: Optional[bool],
  latencia_ms: Optional[int] com 0 <= valor <= 60000)` e
  `SimulacaoPosto(posto: str, indisponivel: bool, latencia_ms: int)`.
- `GET /admin/simulacao` devolve o estado atual. `PUT /admin/simulacao` é
  parcial: só altera os campos enviados; corpo sem nenhum campo → 422.
- O estado continua nas variáveis do módulo, como hoje.

### 2. Agregador: proxy de simulação
- `PostoClient` ganha `async obter_simulacao(posto) -> dict` e
  `async aplicar_simulacao(posto, indisponivel, latencia_ms) -> dict`. Usam o
  mesmo cliente httpx, **sem** retry e **sem** circuit breaker (controle não pode
  ser bloqueado por circuito aberto). Nunca levantam: posto inalcançável vira
  `{"posto", "ok": False, "erro": "<mensagem>"}`.
- Router novo `src/api/routes/simulacao.py`, prefixo `/api/simulacao`:
  - `GET /api/simulacao` → lista A..D `{posto, ok, indisponivel, latencia_ms, erro}`.
  - `PUT /api/simulacao` com `{"postos": ["A","C"], "indisponivel"?: bool,
    "latencia_ms"?: int}` → mesma lista, só dos postos pedidos. `postos` obrigatório
    (1 a 4, valores `A|B|C|D`), e pelo menos um entre `indisponivel` e `latencia_ms`;
    senão 422. Responde 200 mesmo se algum posto estiver inalcançável (`ok: false`).
  - Restaurar tudo: `{"postos": ["A","B","C","D"], "indisponivel": false, "latencia_ms": 0}`.

### 3. Registro de eventos
- `src/api/services/eventos.py`: `RegistroEventos(caminho: Path | None, max_memoria: int = 500)`.
  - `registrar(tipo: str, **campos) -> dict`: acrescenta `ts` (ISO 8601 UTC), guarda
    num buffer circular em memória e, se houver `caminho`, acrescenta uma linha JSON
    ao arquivo (cria a pasta; lock; erro de escrita é logado e ignorado).
  - `recentes(posto: str | None = None, tipo: str | None = None, limite: int = 100) -> list[dict]`,
    do mais recente para o mais antigo.
- Tipos e campos:
  - `tentativa`: `posto`, `tentativa`, `de`, `resultado` (status), `tempo_ms`,
    `timeout` (bool), `erro` (mensagem ou `null`), `cidade`, `combustivel`.
  - `bloqueada`: `posto`, `erro: "circuito aberto"` (consulta recusada sem requisição).
  - `circuito`: `posto`, `de`, `para`, `falhas_consecutivas` (mudança de estado).
  - `consulta`: `consulta_id`, `cidade`, `combustivel`, `estrategia`, `tempo_ms`,
    `sucessos` (int), `indisponiveis` (lista de `{posto, status}`), `parcial` (bool).
  - `simulacao`: `posto`, `indisponivel`, `latencia_ms` (quando um `PUT` é aplicado).
- `CircuitBreaker` ganha o parâmetro opcional `ao_mudar: Callable[[EstadoCircuito, EstadoCircuito, int], None] | None`,
  chamado a cada mudança de estado. O `PostoClient` o liga ao registro.
- `PostoClient` recebe `eventos: RegistroEventos | None` e registra `tentativa` e
  `bloqueada`. `AgregadorService` recebe `eventos` (opcional) e registra `consulta`.
  O router de simulação registra `simulacao`.
- Configuração (`Settings` e `.env.example`): `eventos_log_path` (padrão
  `resultados/logs/eventos.jsonl`; vazio desliga o arquivo, mantendo a memória) e
  `eventos_memoria_max` (padrão 500). `resultados/logs/` já está no `.gitignore`.
- `dependencies.py`: `get_registro_eventos()` (instância única) injetada no
  `criar_posto_client`, no `AgregadorService` e nas rotas.
- `GET /api/eventos?posto=&tipo=&limite=100` (`limite` de 1 a 500) → lista de eventos.

### 4. Testes (pytest, sem rede real)
- Posto (`tests/test_posto_http.py`, CSV temporário no formato da ANP): `GET`/`PUT`
  de simulação, atualização parcial, validação (negativo, acima de 60000, corpo
  vazio), `/admin/indisponivel` e `/disponivel` continuam funcionando, a latência
  aplicada atrasa a consulta **sem bloquear** `/health` (prova do `asyncio.sleep`).
- Proxy (`httpx.MockTransport`): `GET` agrega 4 postos; um inalcançável vira
  `ok: false` sem derrubar os outros; `PUT` em subconjunto só chama aqueles postos;
  validações 422; funciona com circuito aberto (não passa pelo breaker).
- Registro: ordem e buffer circular, filtros, arquivo JSONL com uma linha válida por
  evento, erro de escrita não propaga, `caminho=None` só em memória.
- Integração: uma consulta gera `tentativa` por posto e um `consulta`; falhas
  geram `circuito` e depois `bloqueada`; `PUT /api/simulacao` gera `simulacao`;
  `GET /api/eventos` devolve e filtra.
- `tests/conftest.py`: fixture automática que desliga o arquivo de eventos e zera
  os singletons, para a suíte nunca escrever em `resultados/`.

### 5. Documentação
README: seções "Simulação de falhas em tempo de execução" e "Registro de eventos"
(campos, exemplo de linha, como carregar com pandas) e o roteiro de demonstração
do Circuit Breaker e da recuperação usando `PUT /api/simulacao`.

## Decisões minhas (para você conferir)
- `latencia_ms` entre 0 e 60000; `PUT` parcial; sem autenticação.
- A simulação ignora retry e circuit breaker; resposta sempre 200, com `ok` por posto.
- Eventos do mais recente para o mais antigo; buffer de 500; arquivo
  `resultados/logs/eventos.jsonl`; escrita síncrona de uma linha (aceitável pelo volume).
- Os eventos de `tentativa` não levam `consulta_id` (o id só nasce depois, ao salvar);
  levam `cidade` e `combustivel` para correlação.
- Nomes de tipos de evento e rotas (`/api/simulacao`, `/api/eventos`).

## Fica para quem implementa
Nomes internos, mensagens de erro e formato exato dos logs de texto.
