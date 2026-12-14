# Agregador Concorrente de Preços de Combustíveis — Região Norte

## Trabalho 2 · Aplicação Web com REST e JSON

[Documentação técnica](docs/documentacao.pdf) · [Apresentação](docs/apresentacao.html) · [Demonstração prática](docs/roteiro.md) · [Índice de materiais](docs/README.md)

### Lotes promocionais

O preço de referência vem do CSV. Na demonstração, Horizonte (A) e Tapajós (B) têm descontos de R$ 0,30 e R$ 0,20 por litro, respectivamente. Arara (C) e Vitória (D) já concluíram os seus lotes e só informam o preço normal. Uma reserva aprovada preserva o preço confirmado. Ao esgotar o lote, a consulta seguinte ordena os postos de novo pelo preço vigente.

### Testes com até 100 clientes

[Guia de teste](docs/carga.md) · [Relatório de carga em PDF](resultados/carga/relatorio.pdf) · [Versão HTML](resultados/carga/relatorio.html) · [Resumo em JSON](resultados/carga/resumo.json)

Em **Simulador → Teste de carga**, compare 10 usuários com 0 e 800 ms de atraso de rede. Em **Ofertas → Reservar**, experimente 30 pedidos de 2 L no Horizonte com saldo inicial de 32 L.

Para simular clientes com conexões HTTP independentes, execute `python -m experimentos.carga_http`. O roteiro mede 718 consultas, 50 reservas concorrentes e o reenvio de um pedido com confirmação tardia. Os serviços de teste são temporários. Execute os experimentos em sequência, pois compartilham as portas 8200 e 6201 a 6204.

Valide o laboratório com `python -m unittest tests.test_promocoes tests.test_indisponibilidade tests.test_carga_http -v`. A suíte completa com FastAPI requer as dependências de `requirements.txt` e `python -m pytest -q`.

### Seis experimentos obrigatórios

[Relatório da execução em PDF](resultados/trabalho2/relatorio.pdf) · [Versão HTML](resultados/trabalho2/relatorio.html) · [Consultas em CSV](resultados/trabalho2/consultas.csv) · [Medições em JSON](resultados/trabalho2/medicoes.json) · [Eventos dos circuitos](resultados/trabalho2/eventos.jsonl)

Execute `python -m experimentos.trabalho2` na raiz da API com Python 3.10 ou superior. O roteiro inicia um agregador na porta 8200 e quatro processos de teste nas portas 6201 a 6204, executa os cenários e encerra os processos criados. Deixe essas portas livres. Não é necessário iniciar o frontend. Apenas os dados fictícios temporários desse laboratório são usados. A etapa de recuperação encerra e recria o posto D do teste.

Os dados experimentais arquivados registram a execução anterior à mudança dos descontos. Cada execução substitui os resultados digitais em `resultados/trabalho2`. Para atualizar o PDF, abra o HTML e imprima em A4 sem cabeçalhos do navegador. Para regenerar apenas o HTML e os cinco SVGs com os dados existentes, execute `python -m experimentos.relatorio_web`. No CSV, os tempos são em milissegundos. A fase numérica representa o atraso de D no experimento 2 e o número de clientes por lote no experimento 5.

[Requisitos funcionais, não funcionais e critérios de aceitação](docs/requisitos.md)

Execute `python -m scripts.web_local` na raiz deste repositório com Python 3.10 ou superior. Essa opção de laboratório usa a biblioteca padrão e abre cinco processos locais. O agregador na porta 8000 chama os postos A, B, C e D nas portas 6001 a 6004. Cada posto lê um CSV fictício separado. Mantenha o terminal aberto. Ctrl+C encerra os serviços.

Em outro terminal, execute `npm ci` e `npm run dev` no repositório do frontend. O Vite encaminha as requisições de /api ao agregador. A opção FastAPI com Swagger é `python -m scripts.demo_api --servir` após instalar as dependências. Selecione apenas um dos dois servidores, pois usam as mesmas portas.

Com os quatro postos nos padrões iniciais, execute `python -m scripts.experimento_http` em outro terminal neste diretório. O teste mede as estratégias, aplica 1.500 ms de atraso em D, verifica retry e bloqueio e restaura D para 390 ms. Aguarda a pausa antes de consultar novamente. Os arquivos `resultados/demo/http.html` e `resultados/demo/http.json` registram as medições. Os pedidos e controles são compartilhados entre navegadores. Reiniciar os processos limpa os pedidos. Use apenas em ambiente local de demonstração.

[API REST, gráficos, reservas concorrentes e simulação de falhas](docs/reservas.md) · Gere o relatório local com `python -m scripts.demo_api`.

## Trabalho 1 · Histórico da versão TCP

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

- [Requisitos e modelagem atualizados](docs/README.md).
- Protocolo de aplicação (JSON sobre TCP): [`PROTOCOLO.md`](PROTOCOLO.md).
- Guia de contribuição (branches, commits, PRs): [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Estrutura do repositório

```
.
├── src/                          # Código-fonte da aplicação
│   ├── api/                      # Backend FastAPI (novo)
│   │   ├── core/                 # Configuração, logging
│   │   ├── schemas/              # Pydantic models (request/response)
│   │   ├── routes/               # Endpoints da API
│   │   ├── services/             # Lógica de negócio
│   │   ├── dependencies.py       # Injeção de dependência FastAPI
│   │   └── main.py               # Factory da aplicação + entry point
│   ├── protocolo.py              # Constantes e helpers do protocolo JSON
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
git clone https://github.com/MartinianoGomes/agregador-concorrente-api.git
cd agregador-concorrente-api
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

   # Consulta direta em um posto (GET query params)
   curl "http://localhost:6001/api/consulta?combustivel=gasolina_comum&cidade=Belém"

   # Simular indisponibilidade de um posto (para testes)
   curl -X POST http://localhost:6001/admin/indisponivel
   curl -X POST http://localhost:6001/admin/disponivel

   # Documentação interativa (Swagger UI)
   # Agregador: http://localhost:8000/docs
   # Posto A:   http://localhost:6001/docs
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

## Divisão de responsabilidades do Trabalho 1


Resumo:

| Integrante | Responsabilidade |
| --- | --- |
| Bruno | Agregador (`src/agregador.py`) + integração geral |
| Gustavo | Postos (`src/posto.py`) + `scripts/preparar_csvs.py` |
| João Paulo | Experimentos (`experimentos/`) + relatório técnico + slides |
| Ketly | Modelagem UML (imagens dos diagramas) + revisão dos slides |
| Marília | Documento de requisitos + revisão final |
| Martiniano | Cliente (`src/cliente.py`) + `PROTOCOLO.md` |

## Apresentação do Trabalho 1 · Histórico

- **Data:** 16/11/2026
- **Duração:** 15 a 20 minutos
- **Local:** UNIFESSPA — Campus Marabá
