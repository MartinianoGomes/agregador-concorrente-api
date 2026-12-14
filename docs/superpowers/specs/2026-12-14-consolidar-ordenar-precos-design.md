# Design: Consolidar e ordenar preços recebidos (issue #7)

Branch: `feature/agregador-consolidar-ordenar-7`

## Intenção

Preparar o backend FastAPI para o frontend (#9): cada consulta passa a ter um
`consulta_id`, e o resultado consolidado pode ser relido depois, inclusive
agrupado por posto. Hoje a API não guarda estado e tem a consolidação duplicada
em dois lugares.

## Objetivos

- Uma única função de consolidação, usada pelo agregador TCP e pela API.
- `consulta_id` em toda resposta de `/api/consultas/combinar` (GET e POST).
- `GET /api/consultas/{consulta_id}/resultados` devolve a consulta guardada.
- Pivô por posto: `?pivot=posto`.
- Índice em memória por `(cidade_normalizada, combustivel)`, com endpoint de leitura.
- "Menor preço parcial" = sentido (b): menor preço do ranking atual (já existe)
  e menor preço de cada posto no pivô. A consulta continua síncrona.

## Não objetivos

- Redis (a issue cita como alternativa a "in-memory"; fica só o ponto de extensão).
- Consulta em segundo plano ou resultado que cresce aos poucos.
- Persistência entre reinícios do servidor.
- Mudar o protocolo TCP (`PROTOCOLO.md` v1) ou o comportamento do agregador TCP.

## Anti-objetivos

- Quebrar o cliente CLI, a interface Tkinter, os experimentos ou os testes atuais.
- Memória crescendo sem limite.

## Restrições

- Sem dependência nova (`requirements.txt` não muda).
- Respostas existentes continuam válidas: `consulta_id` entra como campo novo.
- Nenhum `git add`, `commit` ou `push` feito pelo assistente.

## Abordagens consideradas

1. **Mínima, em memória, síncrona. ESCOLHIDA.** Sem dependência nova, testável,
   cabe no escopo.
2. Consulta assíncrona em segundo plano: só se justifica com "parcial" no sentido
   (a); muda o contrato da API e o frontend ainda não existe.
3. Redis: exige servidor externo; excessivo para o trabalho.

## Design

### 1. Consolidação única
`consolidar(respostas: list[dict])` vira função pura em `src/protocolo.py`
(onde a issue já a espera), tolerante a `preco` ausente. `src/agregador.py`
importa de lá e mantém o nome `consolidar` no módulo. `AgregadorService`
converte `PostoResultado` em dict (`model_dump`), chama a função e reconstrói
os modelos, e `_consolidar` deixa de ter lógica própria. Ordenação estável,
por preço crescente.

### 2. Armazenamento
Novo `src/api/services/consulta_store.py`:
- `ConsultaStore` em memória, thread-safe (lock), com limite de itens
  (`CONSULTAS_MAX`, padrão 1000, via config) e descarte do mais antigo.
- `salvar(resp) -> consulta_id` (uuid4 hex) e `obter(id) -> registro | None`.
- Índice `(normalizar_cidade(cidade), combustivel) -> ids`, limpo junto com
  o descarte. Consulta do índice: `listar(cidade, combustivel)`, da mais recente
  para a mais antiga.
- Instância única criada em `dependencies.py`, injetada no `AgregadorService`.

### 3. API
- `ConsultaResponse` ganha `consulta_id: Optional[str]` e `criada_em`
  (ISO 8601, UTC). `executar_consulta` salva e preenche.
- `GET /api/consultas/{consulta_id}/resultados` -> mesma estrutura da resposta
  original. 404 se o id não existe (ou foi descartado).
- `?pivot=posto` -> `{"consulta_id", "consulta", "por_posto": {"A": {preco,
  status, mensagem}, ...}, "menor_preco": {...}}`, com todos os postos,
  incluindo indisponíveis.
- `GET /api/consultas/indice?cidade=&combustivel=` -> lista de
  `{consulta_id, estrategia, menor_preco, tempo_ms, criada_em}` da chave
  (cidade normalizada, combustível). Rota fixa declarada antes da rota com
  `{consulta_id}`.

### 4. Testes (pytest, sem postos reais)
`PostoClient` falso via `app.dependency_overrides`, para respostas determinísticas:
- consolidar: ordem, `preco` None, todos indisponíveis (`menor_preco` null), empate.
- store: salvar/obter, descarte pelo limite, índice consistente após descarte,
  acesso concorrente por threads.
- API: `consulta_id` no GET e no POST, `/resultados` 200 e 404, pivô por posto,
  índice com cidade com e sem acento.
- Regressão: testes atuais de `tests/` continuam passando.

### 5. Documentação
README (endpoints novos) e `PROTOCOLO.md` (nota: a API REST acrescenta
`consulta_id`, sem alterar o protocolo TCP).

## Decisões minhas (para você conferir)
- `consolidar` fica em `src/protocolo.py`, não em módulo novo.
- O pivô de cidade, combustível e estratégia é feito pelo índice (várias
  consultas); o pivô de uma consulta só é por posto, porque os outros eixos têm
  um único valor ali.
- Limite padrão de 1000 consultas e formato do `criada_em`.
- O nome `/indice` para a leitura do índice.

## Fica para quem implementa
Nomes internos, mensagens de erro e detalhes de formatação dos logs.
