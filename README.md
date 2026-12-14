# Agregador Concorrente de Preços de Combustíveis — Região Norte

Trabalho 1 da disciplina **Sistemas Distribuídos** (UNIFESSPA/FACSI), Prof. Gleison de Oliveira Medeiros. Grupo III — Tema 3.

> Aplicação cliente-servidor em Python que consulta, por sockets TCP, preços de combustíveis em quatro postos independentes (redes de abastecimento da Região Norte), nos modos **sequencial** e **concorrente** (threads). Os preços vêm de um recorte da série histórica semanal da ANP.

## Integrantes

- Bruno
- Gustavo
- João Paulo
- Ketly
- Marília
- Martiniano Gomes Barros Cirqueira Neto

## Documentação

- Especificação de requisitos e modelagem UML: [Google Doc do grupo](https://docs.google.com/document/d/1abc/edit) (editável — substituir pelo link real).
- Protocolo de aplicação (JSON sobre TCP): [`PROTOCOLO.md`](PROTOCOLO.md).
- Guia de contribuição (branches, commits, PRs): [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Estrutura do repositório

```
.
├── src/                          # Código-fonte da aplicação
│   ├── protocolo.py              # Constantes, helpers do protocolo JSON e consolidar()
│   ├── posto.py                  # Servidor TCP de um posto (4 instâncias em portas 6001-6004)
│   ├── agregador.py              # Servidor agregador TCP (porta 5000)
│   ├── cliente.py                # Cliente CLI TCP
│   └── api/                      # Backend FastAPI (novo)
│       ├── core/                 # Configuração, logging
│       ├── schemas/              # Pydantic models (request/response)
│       ├── routes/               # Endpoints da API
│       ├── services/             # Lógica de negócio
│       │   ├── posto_http.py     # Servidor HTTP/REST de um posto (portas 6001-6004)
│       │   ├── posto_client.py   # Cliente HTTP assíncrono para postos
│       │   ├── consulta_store.py # Consultas guardadas em memória + índice
│       │   └── agregador_service.py
│       ├── dependencies.py       # Injeção de dependência FastAPI
│       └── main.py               # Factory da aplicação + entry point
├── scripts/
│   ├── preparar_csvs.py          # Baixa o CSV da ANP e gera 4 recortes por rede
│   ├── run_all.sh                # Sobe postos + agregador em uma só execução (Linux/Mac)
│   └── run_all.bat               # Idem para Windows
├── data/                         # CSVs da ANP (gitignored, exceto .gitkeep e README)
├── experimentos/                 # Scripts dos 5 experimentos obrigatórios
├── resultados/                   # Saída bruta dos experimentos (gitignored)
├── tests/                        # Testes básicos (pytest)
└── docs/                         # Links e materiais auxiliares
```

## Requisitos

- Python 3.10 ou superior
- pip (para instalar `pandas`, opcional — se não quiser pandas, use `csv` da stdlib)
- Sistema operacional: Linux, macOS ou Windows

## Instalação

```bash
git clone https://github.com/<organizacao-ou-usuario>/agregador-combustiveis-norte.git
cd agregador-combustiveis-norte
python -m venv .venv
source .venv/bin/activate          # Linux/macOS
.venv\Scripts\activate             # Windows
pip install -r requirements.txt
```

## Preparar os dados da ANP

1. Baixe o CSV da série histórica mais recente em: <https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis>.
2. Coloque o arquivo em `data/anp_bruto.csv`.
3. Execute o script que fatia o CSV em 4 recortes (um por "posto"):

```bash
python scripts/preparar_csvs.py --entrada data/anp_bruto.csv --saida data/
```

O script gera `data/anp_posto_a.csv`, `data/anp_posto_b.csv`, `data/anp_posto_c.csv` e `data/anp_posto_d.csv`, cada um contendo um subconjunto distinto dos pontos de venda da Região Norte.

## Rodar a aplicação

### Modo TCP (Legado - compatibilidade)

**Linux/macOS** — em um terminal:

```bash
./scripts/run_all.sh
```

**Windows** — em um Prompt de Comando:

```bat
scripts\run_all.bat
```

Os scripts sobem os 4 postos (portas 6001–6004) e o agregador (porta 5000) em processos separados. Para parar tudo, Ctrl+C.

**Em outro terminal**, inicie o cliente:

```bash
python -m src.cliente --host localhost --porta 5000
```

### Modo FastAPI (Novo - REST API)

1. **Configure as variáveis de ambiente** (opcional - usa padrões se omitido):
   ```bash
   cp .env.example .env
   # Edite .env se necessário
   ```

2. **Inicie os 4 postos HTTP** (cada um em um terminal separado):
   ```bash
   # Posto A
   python -m src.api.services.posto_http --nome A --porta 6001 --anp data/anp_posto_a.csv
   # Posto B
   python -m src.api.services.posto_http --nome B --porta 6002 --anp data/anp_posto_b.csv
   # Posto C
   python -m src.api.services.posto_http --nome C --porta 6003 --anp data/anp_posto_c.csv
   # Posto D
   python -m src.api.services.posto_http --nome D --porta 6004 --anp data/anp_posto_d.csv
   ```

   > **Consultas guardadas:** ficam só em memória e o backend guarda no máximo `CONSULTAS_MAX` (padrão 1000, configurável no `.env`); ao passar do limite a mais antiga é descartada, e reiniciar o backend apaga todas. Um id descartado responde 404.

   > **Dica:** Use `--latencia-ms N` para simular latência artificial (ex.: `--latencia-ms 200`).
   > Use os endpoints `/admin/indisponivel` e `/admin/disponivel` para simular falhas.

3. **Inicie o backend FastAPI** (em outro terminal):
   ```bash
   python -m src.api.main
   # Ou com uvicorn diretamente:
   uvicorn src.api.main:app --reload --port 8000
   ```

4. **Teste a API**:
   ```bash
   # Health check do agregador
   curl http://localhost:8000/health

   # Health check de um posto individual
   curl http://localhost:6001/health

   # Consulta de preços no agregador (POST JSON)
   curl -X POST http://localhost:8000/api/consultas/combinar \
     -H "Content-Type: application/json" \
     -d '{"combustivel": "gasolina_comum", "cidade": "Belém", "estrategia": "concorrente"}'

   # Consulta de preços no agregador (GET query params)
   curl "http://localhost:8000/api/consultas/combinar?combustivel=gasolina_comum&cidade=Belém&estrategia=concorrente"

   # Toda consulta devolve "consulta_id" e "criada_em". Reler uma consulta guardada:
   curl "http://localhost:8000/api/consultas/<consulta_id>/resultados"

   # Mesma consulta reorganizada por posto (todos os postos, com ou sem preço)
   curl "http://localhost:8000/api/consultas/<consulta_id>/resultados?pivot=posto"

   # Consultas já feitas para uma cidade e combustível (sem acento/caixa), mais recente primeiro
   curl "http://localhost:8000/api/consultas/indice?cidade=belem&combustivel=gasolina_comum"

   # Consulta direta em um posto (GET query params)
   curl "http://localhost:6001/api/consulta?combustivel=gasolina_comum&cidade=Belém"

   # Simular indisponibilidade de um posto (para testes)
   curl -X POST http://localhost:6001/admin/indisponivel
   curl -X POST http://localhost:6001/admin/disponivel

   # Estado do circuit breaker de cada posto
   curl http://localhost:8000/api/postos/estado

   # Documentação interativa (Swagger UI)
   # Agregador: http://localhost:8000/docs
   # Posto A:   http://localhost:6001/docs
   ```

### Tolerância a falhas (retry e circuit breaker)

O backend FastAPI protege cada posto com **timeout**, **retry** e **circuit breaker**. Uma falha em um posto nunca derruba a consulta: os outros postos respondem normalmente.

| Variável (`.env`) | Padrão | Significado |
| --- | --- | --- |
| `TIMEOUT_POSTO_S` | 5.0 | tempo máximo de espera por um posto |
| `RETRY_TENTATIVAS` | 3 | tentativas por consulta a um posto (inclui a primeira; `1` desliga o retry) |
| `RETRY_ESPERA_S` | 0.2 | espera base entre tentativas (dobra a cada uma: 0,2 s, 0,4 s) |
| `CB_LIMITE_FALHAS` | 3 | consultas com falha seguidas para abrir o circuito |
| `CB_ESPERA_S` | 10.0 | tempo com o circuito aberto antes de testar o posto de novo |

**O que conta como falha.** Conexão recusada, HTTP 5xx, resposta `indisponivel` e timeout. Conexão recusada, 5xx e `indisponivel` são repetidos; o **timeout não é repetido** (já gastou o tempo máximo), mas conta para o circuito. Respostas válidas (`sucesso`, `nao_atendida`, HTTP 4xx) não são falha. O circuito conta por consulta ao posto, depois dos retries.

**Estados do circuito de cada posto:**
- `closed`: normal; as consultas chamam o posto.
- `open`: depois de `CB_LIMITE_FALHAS` falhas seguidas. As consultas respondem na hora `indisponivel` com a mensagem `circuito aberto`, sem chamar o posto.
- `half_open`: passados `CB_ESPERA_S`, uma única consulta de teste é enviada. Se der certo, o circuito volta a `closed`; se falhar, volta a `open`. É assim que um posto se recupera **sem reiniciar o sistema**.

**Demonstração:**
```bash
curl -X POST http://localhost:6004/admin/indisponivel      # derruba o posto D
# repita 3 consultas em /api/consultas/combinar ...
curl http://localhost:8000/api/postos/estado               # D aparece como "open"
curl -X POST http://localhost:6004/admin/disponivel        # D volta
# espere 10 s e consulte de novo
curl http://localhost:8000/api/postos/estado               # D volta a "closed"
```

Cada tentativa é registrada no log com o posto, o número da tentativa, o resultado e o tempo em ms; as mudanças de estado do circuito também são registradas.

### Simulação de falhas em tempo de execução

Os postos aceitam atraso artificial e indisponibilidade **sem reiniciar**. O agregador expõe um ponto único para controlá-los, então ninguém precisa conhecer as portas dos postos:

```bash
# Estado atual da simulação nos 4 postos
curl http://localhost:8000/api/simulacao

# Atraso de 1,5 s no posto D
curl -X PUT http://localhost:8000/api/simulacao -H "Content-Type: application/json" \
  -d '{"postos": ["D"], "latencia_ms": 1500}'

# Posto D fora do ar (os demais continuam)
curl -X PUT http://localhost:8000/api/simulacao -H "Content-Type: application/json" \
  -d '{"postos": ["D"], "indisponivel": true}'

# Restaurar tudo
curl -X PUT http://localhost:8000/api/simulacao -H "Content-Type: application/json" \
  -d '{"postos": ["A","B","C","D"], "indisponivel": false, "latencia_ms": 0}'
```

- `postos`: de 1 a 4 entre `A`, `B`, `C`, `D`. Informe ao menos um entre `indisponivel` e `latencia_ms` (0 a 60000); o que não for enviado não muda.
- A resposta lista cada posto com `ok`, `indisponivel`, `latencia_ms` e `erro`. Um posto inalcançável vem com `ok: false` e o motivo, sem derrubar os outros.
- A simulação **não passa por retry nem circuit breaker**, então funciona mesmo com o circuito de um posto aberto.
- Cada alteração aplicada gera um evento `simulacao` no [registro de eventos](#registro-de-eventos). Os endpoints antigos `/admin/indisponivel` e `/admin/disponivel` dos postos continuam valendo, assim como `--latencia-ms` na inicialização.
- Os endpoints de simulação **não têm autenticação**: são para testes e demonstração.

**Roteiro de demonstração** (com os 4 postos HTTP e o backend no ar):

1. **Consulta normal:** `curl "http://localhost:8000/api/consultas/combinar?combustivel=etanol&cidade=Belém"` devolve os 4 postos.
2. **Latência artificial:** `PUT` com `{"postos": ["D"], "latencia_ms": 1500}`; consulte de novo e compare `tempo_ms`.
3. **Interrupção:** `PUT` com `{"postos": ["D"], "indisponivel": true}`; a consulta devolve os 3 postos e D em `indisponiveis` (**resultado parcial**).
4. **Circuit Breaker:** repita a consulta 3 vezes e veja `GET /api/postos/estado` mostrar D `open`; as consultas seguintes recusam D na hora (`circuito aberto`).
5. **Recuperação:** `PUT` com `{"postos": ["D"], "indisponivel": false, "latencia_ms": 0}`, espere `CB_ESPERA_S` (10 s) e consulte; D passa por `half_open` e volta a `closed`.
6. **Evidência:** `curl "http://localhost:8000/api/eventos?posto=D&limite=30"` ou o arquivo `resultados/logs/eventos.jsonl`.

### Registro de eventos

Além do log de texto, o backend grava **eventos estruturados** (um JSON por linha, o formato JSON Lines) em `resultados/logs/eventos.jsonl` e guarda os últimos `EVENTOS_MEMORIA_MAX` (padrão 500) em memória. Eles cobrem o que o enunciado pede na seção 6.6: serviço consultado, data e hora, tempo de resposta, timeout, erros de comunicação, tentativas de recuperação e situação de disponibilidade. Para guardar só em memória, deixe `EVENTOS_LOG_PATH` vazio.

| `tipo` | Quando | Campos principais |
| --- | --- | --- |
| `tentativa` | cada requisição a um posto | `posto`, `tentativa`, `de`, `resultado`, `tempo_ms`, `timeout`, `erro`, `cidade`, `combustivel` |
| `bloqueada` | consulta recusada com o circuito aberto | `posto`, `erro` |
| `circuito` | mudança de estado do circuito | `posto`, `de`, `para`, `falhas_consecutivas` |
| `consulta` | fim de uma consulta | `consulta_id`, `cidade`, `combustivel`, `estrategia`, `tempo_ms`, `sucessos`, `indisponiveis`, `parcial` |
| `simulacao` | alteração da simulação de falhas | `posto`, `indisponivel`, `latencia_ms` |

Todo evento tem também `ts` (data e hora em UTC, ISO 8601). `parcial` é verdadeiro quando algum posto respondeu e outro falhou; `nao_atendida` não conta como falha. Exemplo de linha:

```json
{"ts": "2026-12-14T15:04:05.123456+00:00", "tipo": "tentativa", "posto": "D", "tentativa": 2, "de": 3, "resultado": "indisponivel", "tempo_ms": 3.4, "timeout": false, "erro": "Connection refused", "cidade": "Belém", "combustivel": "etanol"}
```

```bash
# Últimos eventos de um posto, por tipo
curl "http://localhost:8000/api/eventos?posto=D&tipo=circuito&limite=20"
```

```python
# Análise dos experimentos
import pandas as pd
eventos = pd.read_json("resultados/logs/eventos.jsonl", lines=True)
eventos[eventos.tipo == "tentativa"].groupby("posto").tempo_ms.describe()
```

## Rodar os experimentos

Cada experimento **sobe e derruba sozinho** os 4 postos e o agregador (portas 7000–7004, para não colidir com o `run_all`). Basta ter os CSVs em `data/` e `matplotlib` instalado.

```bash
python -m experimentos.exp_1_sequencial
python -m experimentos.exp_2_concorrente
python -m experimentos.plot_comparativo        # gráficos 1 × 2
python -m experimentos.exp_3_latencia          # latência × tempo, speedup
python -m experimentos.exp_4_multiplos_clientes
python -m experimentos.exp_5_indisponibilidade # cenários A, B e C com PASS/FAIL
python -m experimentos.executar_todos          # tudo em sequência
```

Opções comuns: `--cidade`, `--combustivel` (padrão: Belém / gasolina_comum). Os exps. 1 e 2 aceitam `--externo` para usar o agregador do `run_all` (porta 5000).

Saída em `resultados/`: JSON com os dados brutos e estatísticas, PNGs dos gráficos e `logs/` dos processos.

### Experimentos REST (Trabalho 2)

Os seis experimentos do enunciado rodam contra o **backend REST**, com 4 postos HTTP e o backend como processos reais e independentes (backend na porta 7100, postos A–D em 7101–7104). Cada experimento sobe e derruba tudo sozinho e recusa começar se alguma dessas portas estiver ocupada.

```bash
python -m experimentos.rest.exp_1_normal            # funcionamento normal (tempo total e por posto)
python -m experimentos.rest.exp_2_latencia          # latência de 0 a 8000 ms (timeout de 5 s)
python -m experimentos.rest.exp_3_indisponivel      # D fora, D encerrado durante a consulta, D pendurado
python -m experimentos.rest.exp_4_circuit_breaker   # circuito abre, bloqueia, HALF-OPEN, volta a CLOSED
python -m experimentos.rest.exp_5_simultaneas       # 1 a 50 clientes simultâneos
python -m experimentos.rest.exp_6_recuperacao       # D encerrado e reiniciado sem reiniciar o backend
python -m experimentos.rest.executar_todos          # os seis em sequência + RESUMO.md
```

Opções: `--cidade`, `--combustivel`, `--rodadas` e `--rapido` (menos rodadas e pontos, só para conferir o funcionamento; grava arquivos com sufixo `_rapido`). Todos usam a configuração padrão do backend (timeout 5 s, 3 tentativas, circuito abre com 3 falhas), gravada no campo `config` de cada JSON; os exps. 4 e 6 usam espera do circuito de 3 s para durarem menos.

Saída em `resultados/rest/`: `exp_N_<nome>.json` (dados brutos, estatísticas, configuração e trechos do registro de eventos), PNGs, `exp_N_<nome>_tabela.md` e `RESUMO.md`. Os logs de processo e o registro de eventos completo ficam em `resultados/rest/logs/` (ignorada pelo git). O tempo individual de cada posto vem dos eventos `tentativa` gravados pelo backend durante cada consulta.

## Divisão de responsabilidades

Ver a [issue inicial no GitHub](#) (a criar) ou a [proposta inicial no doc do grupo](https://claude.ai/artifact/T1jSLmcGik6xKXDqK5aL2B#divis%C3%A3o-de-atividades-6-integrantes).

Resumo:

| Integrante | Responsabilidade |
| --- | --- |
| Bruno | Agregador (`src/agregador.py`) + integração geral |
| Gustavo | Postos (`src/posto.py`) + `scripts/preparar_csvs.py` |
| João Paulo | Experimentos (`experimentos/`) + relatório técnico + slides |
| Ketly | Modelagem UML (imagens dos diagramas) + revisão dos slides |
| Marília | Documento de requisitos + revisão final |
| Martiniano | Cliente (`src/cliente.py`) + `PROTOCOLO.md` |

## Apresentação

- **Data:** 16/11/2026
- **Duração:** 15 a 20 minutos
- **Local:** UNIFESSPA — Campus Marabá
