# Abastece Norte · Contrato REST e modelagem

UNIFESSPA · FACSI · Sistemas Distribuídos · Trabalho 2 · Grupo III

## Arquitetura distribuída

![Componentes HTTP do laboratório](arquitetura-web.svg)

A consulta entre processos do Trabalho 1 passou de sockets TCP com enquadramento próprio para HTTP com JSON em UTF-8. O navegador faz chamadas relativas a `/api`. O Vite as encaminha para o agregador. A interface não consulta os quatro CSVs. Cada processo de posto lê seu próprio arquivo e responde ao agregador. Na configuração padrão o agregador usa a porta 8000 e os postos usam 6001 a 6004.

A implementação de laboratório usa a biblioteca padrão do Python. O agregador recebe requisições em threads e agenda as consultas em um laço assíncrono. As operações HTTP bloqueantes são executadas em threads auxiliares. No modo sequencial, o agregador espera cada posto antes de iniciar o seguinte. No concorrente, ele dispara as quatro chamadas e aguarda seus resultados. As falhas são isoladas por posto.

O carregador mantém a coleta mais recente de cada estabelecimento por CNPJ, cidade e combustível. Entre essas coletas, escolhe a de menor preço por rede. A demonstração gera CSVs fictícios. O estoque, os pedidos e os circuitos ficam em memória. O sistema é de laboratório, sem autenticação ou pagamento. Mantenha as portas restritas à máquina local.

## Casos de uso

![Atores e operações](casos-web.svg)

Cliente e operador representam papéis na demonstração. A interface não impõe separação de permissões. O mesmo usuário pode executar os dois papéis.

| Operação | Fluxo e condição de saída | Requisitos |
| --- | --- | --- |
| Consultar preços | Escolher cidade, combustível e estratégia. Receber ranking, tempo e falhas por rede. Se nenhuma responder, exibir ausência de ofertas. | RF01 a RF07, RF14 |
| Reservar e consultar pedidos | Escolher o lote e a quantidade. Confirmar somente se houver saldo. Conferir o recibo e o histórico. | RF15, RF16, RNF07 e RNF08 |
| Comparar tempos | Medir os dois modos para a mesma consulta e verificar a cobertura antes de comparar. | RF10 e RF13 |
| Controlar falhas | Alterar o atraso ou a disponibilidade, consultar, restaurar o serviço e observar a sondagem. | RF08 a RF12 |
| Simular disputa | Enviar várias reservas ao mesmo posto e verificar a ordem de processamento e os saldos. | RF16 e RNF07 |

A operação de reserva protege, com um lock por processo, a verificação do saldo, a baixa integral e a gravação do recibo. A ordem dos recibos reflete a entrada na seção protegida. O sistema não garante a ordem de envio pela rede.

## Sequência da consulta principal

![Consulta concorrente com falha em D](sequencia-web.svg)

Cenário do laboratório com os quatro circuitos inicialmente fechados. O bloco paralelo reúne quatro chamadas. As linhas tracejadas horizontais representam respostas. O posto D ultrapassa o limite nas duas tentativas. O agregador ordena os três preços válidos e devolve o motivo da falha junto com os resultados.

O cliente recebe HTTP 200 mesmo quando o conjunto de ofertas está incompleto. O ranking usa o preço vigente por litro. A e B recebem descontos simulados de R$ 0,30 e R$ 0,20 por litro enquanto houver saldo. C e D começam com os lotes concluídos. Esgotado o lote, o preço normal volta ao ranking apenas para consulta. O último recibo aprovado conserva o desconto.

Se o próprio agregador não responder, o navegador exibe um erro de comunicação. A prévia offline é uma opção separada e não substitui automaticamente os resultados HTTP.

## Circuit Breaker e recuperação

![Disjuntor independente por posto](circuito-web.svg)

Em CLOSED, timeout, indisponibilidade, erro de transporte, HTTP 408, 429 ou 5xx permitem uma repetição após 100 ms. O limite por tentativa é de 1 s. O atraso nominal máximo é de 390 ms, deixando 610 ms para rede e escalonamento. Uma resposta sem cobertura indica um serviço acessível. Erros de validação não acionam retry.

Duas falhas temporárias na mesma consulta abrem o circuito por 5 s. Em OPEN não há chamada ao posto. Em HALF-OPEN a próxima consulta permite uma única sondagem. Outras solicitações simultâneas ficam sem a oferta desse posto enquanto o teste estiver em andamento. O sucesso fecha o circuito. Outra falha reabre o circuito. O retorno do serviço e a liberação do circuito são eventos distintos.

O registro em `logs/consultas.jsonl` contém um objeto por evento, com ID, posto, início UTC, tentativa, tempo em ms, status, mensagem e estados anterior e posterior. O mesmo ID relaciona as duas tentativas de leitura de um posto. A tentativa zero indica bloqueio. Os arquivos giram ao atingir 5 MB, com até três cópias anteriores.

## Endpoints REST

O contrato abaixo corresponde a `python -m scripts.web_local`. Use A, B, C ou D no lugar de `{id}`. Em GET, envie campos na URL. Em POST e PUT, use `Content-Type: application/json`. O frontend acessa o agregador pelo proxy do Vite.

### Agregador · porta 8000

| Método | Caminho | Entrada e retorno |
| --- | --- | --- |
| GET | /health | Processo ativo. Não testa os quatro postos. |
| GET ou POST | /api/consultas/combinar | Cidade, combustível e estratégia opcional. Ranking, falhas, menor preço, tempo e SVGs. |
| POST | /api/consultas/comparar | Cidade e combustível. Executa as duas estratégias e retorna resultados por modo e gráfico. |
| PUT | /api/postos/{id}/controle | Substitui os ajustes do posto e confirma a configuração. |
| POST | /api/postos/{id}/reservas | Recebe pedido individual. Retorna recibo e, em caso de saldo insuficiente, alternativas. |
| GET | /api/postos/{id}/reservas | Lista de recibos do posto. |
| POST | /api/postos/{id}/disputa | Recebe quantidades, gera IDs e devolve pedidos ordenados e gráfico do saldo. |

### Postos · portas 6001 a 6004

| Método | Caminho | Entrada e retorno |
| --- | --- | --- |
| GET | /health | Identificador e estado do processo. Pode responder durante a indisponibilidade simulada. |
| GET ou POST | /api/consulta | Cidade e combustível. Resposta individual com status e oferta quando disponível. |
| PUT | /admin/controle | Define atraso, indisponibilidade e duração. O controle permanece acessível durante a falha simulada. |
| GET ou POST | /api/reservas | GET lista recibos. POST executa uma reserva. A busca de alternativas cabe ao agregador. |

A variante FastAPI oferece também Swagger em `/docs` e POST em `/admin/indisponivel` e `/admin/disponivel` nos postos. Ela consulta os postos por GET. O controle e a disputa no agregador FastAPI exigem `MODO_DEMO=true`. Os testes HTTP entregues usaram a biblioteca padrão.

## Mensagens de consulta

A cidade é texto não vazio. O combustível aceita `gasolina_comum`, `gasolina_aditivada`, `etanol` ou `diesel_s10`. A estratégia padrão é `concorrente`. A alternativa é `sequencial`. O posto recebe os campos da consulta, mas apenas o agregador decide a estratégia.

### POST /api/consultas/combinar

```json
{"cidade":"Belém","combustivel":"gasolina_comum","estrategia":"concorrente"}
```

### Resposta individual do posto A

```json
{
  "posto":"A","nome":"Horizonte","endereco":"Avenida Exemplo, 100",
  "data_coleta":"2026-12-14","preco_normal":5.89,"preco":5.59,
  "desconto_por_litro":0.30,"promocao_ativa":true,"status":"sucesso",
  "capacidade_litros":32,"litros_disponiveis":32
}
```

### Resposta agregada parcial · exemplo abreviado

```json
{
  "consulta":{"cidade":"Belém","combustivel":"gasolina_comum","estrategia":"concorrente"},
  "resultados":[{"posto":"A","preco":5.59,"status":"sucesso"},
                {"posto":"B","preco":5.75,"status":"sucesso"},
                {"posto":"C","preco":5.99,"status":"sucesso"}],
  "indisponiveis":[{"posto":"D","status":"indisponivel","circuito":"OPEN",
                    "mensagem":"Circuito bloqueado","tentativas":[]}],
  "menor_preco":{"posto":"A","preco":5.59},"tempo_ms":331.2
}
```

Valores monetários representam reais. O preço é por litro e a data usa AAAA-MM-DD. Os tempos são números em ms. A resposta completa acrescenta os metadados do posto, o tempo individual, o circuito e as tentativas com início UTC, evento, status e tempo. O campo `graficos` contém os SVGs de preços, estoque e tempos como texto. Sem ofertas, o ranking é vazio e o menor preço é nulo.

Os estados da consulta são `sucesso`, `nao_atendida`, `indisponivel`, `timeout` e `erro`. Ausência de cobertura não significa pane. A comparação traz `resultados.sequencial`, `resultados.concorrente` e `grafico`. As duas medições compartilham os circuitos.

## Mensagens de controle e de reserva

### PUT /api/postos/D/controle

```json
{"indisponivel":true,"latencia_ms":390,"duracao_s":5}
```

O atraso aceita inteiros de 0 a 30.000 ms. A duração aceita de 0 a 300 s. Zero significa retorno manual quando a falha está ativa. Campos omitidos voltam aos padrões de disponibilidade, atraso zero e duração zero. Para restaurar D, envie `{"indisponivel":false,"latencia_ms":390}`.

### POST /api/postos/A/reservas

```json
{"pedido_id":"a-01","cidade":"Belém","combustivel":"gasolina_comum","litros":16}
```

```json
{
  "pedido_id":"a-01","ordem":1,"posto":"A","cidade":"belem",
  "combustivel":"gasolina_comum","litros":16,"preco":5.59,
  "preco_normal":5.89,"total":89.44,"economia":4.80,"status":"reservado","litros_disponiveis":16
}
```

O identificador aceita de 1 a 100 letras ASCII, números, hífens ou sublinhados. O volume é um inteiro de 1 a 10.000 L. O mesmo identificador e conteúdo no mesmo posto devolvem o recibo original. A recusa `saldo_insuficiente` retorna total e economia iguais a zero. O preço normal é informativo e não há cobrança automática após o fim da promoção. O agregador inclui alternativas com saldo suficiente, sem transferência automática.

### POST /api/postos/A/disputa

```json
{"cidade":"Belém","combustivel":"gasolina_comum","litros":[16,16,16]}
```

A lista contém de 2 a 30 volumes. O retorno contém `pedidos` e `grafico`. Cada execução cria novos IDs e pode consumir estoque. Um resultado `sem_confirmacao` exige consultar o histórico. Não repita a disputa automaticamente.

### Erros de operação

HTTP 422 indica parâmetros inválidos, 404 pode indicar oferta inexistente, 409 sinaliza reutilização de ID com conteúdo diferente e 503 indica indisponibilidade ou falta de confirmação. Falhas de escrita podem ocorrer após uma baixa. Consulte o histórico ou repita apenas o pedido individual com o mesmo ID e no mesmo posto. O histórico não sobrevive ao reinício do processo.
