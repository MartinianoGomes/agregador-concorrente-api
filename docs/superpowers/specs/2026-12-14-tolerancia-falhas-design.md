# Design: Tolerância a falhas no agregador (issue #14)

Branch: `feature/agregador-tolerancia-falhas-14`

## Intenção

Hoje, um posto fora do ar é consultado de novo, com a espera completa, a cada
requisição, e uma falha inesperada em um posto pode derrubar a consulta inteira.
O agregador deve limitar a espera, repetir falhas rápidas, parar de insistir em
posto doente (circuit breaker) e voltar a usá-lo sozinho quando ele se recuperar,
sem reiniciar o sistema.

## Objetivos

- Timeout por posto (já existe, `TIMEOUT_POSTO_S`): manter e cobrir com teste.
- Retry com espera crescente para falhas rápidas.
- Circuit breaker por posto com estados CLOSED, OPEN e HALF-OPEN.
- Falha de um posto nunca interrompe a consulta nem a aplicação.
- Log de erros, tentativas, tempo de resposta e mudanças de estado do circuito.
- Recuperação automática via HALF-OPEN, sem reiniciar.
- `GET /api/postos/estado` mostra o estado de cada circuito.

## Não objetivos

- Retry em timeout (decisão do dono: o timeout já gastou o tempo máximo).
- Reset manual do circuito por endpoint.
- Persistir estado dos circuitos entre reinícios.
- Aplicar breaker/retry ao agregador TCP legado (`src/agregador.py`).
- Bulkhead, rate limit, cache de resultados antigos.
- Biblioteca externa (`tenacity`, `pybreaker`).

## Anti-objetivos

- Mudar o contrato da API REST ou o `PROTOCOLO.md` (sem status novo).
- Consulta concorrente ficar mais lenta que hoje no caminho feliz.
- Testes que dormem de verdade ou dependem dos postos reais.

## Restrições

- Sem dependência nova (`requirements.txt` não muda).
- Configuração via `Settings` / `.env`.
- Testes existentes continuam passando.
- Nenhum `git add`, `commit` ou `push` feito pelo assistente.

## Abordagens consideradas

1. **Embutida no `PostoClient`, sem dependência nova. ESCOLHIDA.** Um único ponto
   de chamada aos postos; código pequeno, testável e demonstrável.
2. Biblioteca pronta: dependências novas, breakers não pensados para async.
3. Camada separada em volta do `PostoClient`: abstração a mais, pois só há um
   ponto de chamada.

## Design

### 1. Módulo `src/api/services/resiliencia.py` (novo)
- `EstadoCircuito` (enum): `CLOSED`, `OPEN`, `HALF_OPEN`.
- `CircuitBreaker(limite_falhas: int, espera_abertura_s: float, relogio: Callable[[], float] = time.monotonic)`:
  - CLOSED: conta falhas consecutivas; um sucesso zera; ao atingir o limite vai a OPEN.
  - OPEN: `permitir()` devolve `False` sem chamar o posto; passado `espera_abertura_s`, vai a HALF-OPEN.
  - HALF-OPEN: libera **uma** chamada de teste (as demais são recusadas enquanto ela
    está em andamento). Sucesso → CLOSED; falha → OPEN, reiniciando a espera.
  - `registrar_sucesso()`, `registrar_falha()`, `snapshot()` com estado, falhas
    consecutivas e segundos até a próxima tentativa (quando OPEN).
  - Loga cada mudança de estado.
- `esperas_retry(tentativas: int, base_s: float) -> list[float]`: esperas crescentes
  (`base, 2*base, ...`), `tentativas - 1` valores.

### 2. `PostoClient`
- Um `CircuitBreaker` por posto.
- Cada consulta a um posto: se o breaker não permite, devolve na hora
  `PostoResultado(status="indisponivel", mensagem="circuito aberto")`, sem requisição.
- Senão faz até `retry_tentativas` tentativas, dormindo entre elas (`dormir`
  injetável). Cada tentativa é logada com posto, nº da tentativa, resultado e tempo em ms.
- **Falha** (conta para o breaker e para o retry): conexão recusada, HTTP 5xx,
  resposta com `status: "indisponivel"`. **Timeout** conta para o breaker, mas **não
  é repetido**. Resposta 2xx com `sucesso` ou `nao_atendida`, HTTP 4xx e `erro` de
  entrada inválida são respostas do posto: não são falha, não repetem.
- O breaker conta **por consulta ao posto** (depois dos retries), não por tentativa.
- O resultado final da chamada é registrado no breaker (sucesso ou falha).
- `consultar_todos` nunca levanta por causa de um posto: qualquer exceção inesperada
  vira `PostoResultado(status="erro")` daquele posto e as outras respostas seguem.
- `PostoClient.estados() -> list[dict]` lê os `snapshot()` dos breakers.
- Para testar: o construtor aceita `transport` (httpx), `relogio` e `dormir`.

### 3. Configuração (`Settings` e `.env.example`)
| Campo | Padrão | Significado |
| --- | --- | --- |
| `retry_tentativas` | 3 | tentativas por consulta a um posto (inclui a primeira) |
| `retry_espera_s` | 0.2 | espera base entre tentativas (dobra a cada uma) |
| `cb_limite_falhas` | 3 | falhas consecutivas para abrir o circuito |
| `cb_espera_s` | 10.0 | tempo em OPEN antes de testar em HALF-OPEN |

### 4. Endpoint
`GET /api/postos/estado` (novo `src/api/routes/postos.py`), lista, em ordem A..D:
`{"posto", "estado": "closed|open|half_open", "falhas_consecutivas", "proxima_tentativa_em_s"}`
(`proxima_tentativa_em_s` é `null` fora de OPEN).

### 5. Testes (pytest, determinísticos)
`httpx.MockTransport` + relógio falso + `dormir` falso:
- breaker: abre no limite, recusa em OPEN, vai a HALF-OPEN após a espera, fecha com
  sucesso, reabre com falha, só uma chamada de teste em HALF-OPEN, sucesso zera falhas.
- retry: conexão recusada e 5xx repetem até o limite; timeout **não** repete;
  4xx e `nao_atendida` não repetem; esperas crescentes `0.2, 0.4`.
- posto com circuito aberto responde na hora, sem requisição.
- um posto levantando exceção inesperada não afeta os outros três.
- recuperação: posto cai, circuito abre, posto volta, HALF-OPEN fecha o circuito.
- endpoint de estado: estrutura e transição visível.
- regressão: testes atuais passam; o caminho feliz não faz retry nem espera.

### 6. Documentação
README: seção de tolerância a falhas (parâmetros, estados, endpoint).

## Decisões minhas (para você conferir)
- Padrões: 3 tentativas, espera base 0,2 s, abre com 3 falhas, 10 s até HALF-OPEN.
- O breaker conta por consulta (depois dos retries), não por tentativa.
- Retry também para `indisponivel` simulado pelo `/admin/indisponivel` (responde 200).
- HTTP 4xx não conta como falha do posto.
- Rota `/api/postos/estado` em router próprio, fora de `/api/consultas`.

## Fica para quem implementa
Nomes internos, textos de log e formato exato das mensagens.
