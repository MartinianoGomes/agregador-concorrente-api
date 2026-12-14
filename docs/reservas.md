# Experimento de consultas e reservas

Execute os comandos na raiz do repositório com Python 3.10 ou superior.

## Relatório sem dependências externas

```sh
python -m scripts.demo_api
python -m unittest tests.test_promocoes tests.test_indisponibilidade -v
```

Abra `resultados/demo/relatorio.html` no navegador. Os números brutos estão em `resultados/demo/resultados.json`. Cada execução substitui os arquivos fictícios em `resultados/demo/`. Os CSVs da ANP ficam intactos.

O relatório mede chamadas assíncronas locais com atrasos artificiais, sem o custo da rede. A consulta é de gasolina comum em Belém. O limite local é 800 ms e a pausa é 100 ms para acelerar o teste. D passa de 390 a 1.100 ms para provocar falha. Três threads disputam 32 L em pedidos de 16 L. A ordem depende de quem entrar primeiro na seção protegida pelo lock.

## Quatro servidores HTTP e agregador

Em um ambiente virtual ativo, execute

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m scripts.demo_api --servir
```

Abra [Swagger do agregador](http://127.0.0.1:8000/docs). A demonstração usa os postos A a D nas portas 6001 a 6004, cada um com seu CSV e seu próprio processo. Encerre com Ctrl+C. O comando ativa `MODO_DEMO` apenas no agregador local. As rotas administrativas dos postos são de laboratório, sem autenticação. Mantenha todos os serviços acessíveis apenas na interface local.

Se um processo de posto encerrar no modo FastAPI, o lançador mantém o agregador e os outros postos ativos e imprime o comando para reabrir somente o posto que parou. Execute esse comando em um segundo terminal da API, com o mesmo ambiente virtual. Depois da pausa de 5 s, faça uma nova consulta para a sondagem. Encerre o posto aberto manualmente com Ctrl+C no próprio terminal.

O controle **Desligar** apenas simula a falha e preserva os pedidos. Para desfazer essa simulação, desmarque a opção, aplique e consulte após a pausa. Se o processo realmente encerrou, será necessário iniciá-lo novamente. A reinicialização descarta o estoque alterado e o histórico daquele posto.

Para testar com os recortes ANP, use os comandos individuais de `src/api/services/posto_http.py` em vez do lançador. A oferta usa o menor preço entre as coletas mais recentes por CNPJ, com nome, endereço e data quando disponíveis. Os lotes promocionais são simulados, inclusive ao usar preços históricos.

### Roteiro no Swagger

Em cada rota, escolha *Try it out*, preencha os parâmetros e use *Execute*.

1. Envie `{"cidade":"Belém","combustivel":"gasolina_comum"}` para `POST /api/consultas/comparar`. O retorno traz as duas medições, com gráficos SVG em texto. As rodadas compartilham circuitos. Compare as tentativas e os postos respondentes antes de interpretar tempos durante falhas.
2. Em `POST /api/postos/A/disputa`, envie `{"cidade":"Belém","combustivel":"gasolina_comum","litros":[16,16,16]}`. Em uma instância nova, A aprova dois pedidos e recusa um. Confira o gráfico do saldo e `GET /api/postos/A/reservas`. Cada execução da disputa cria novos pedidos.
3. Envie `{"pedido_id":"compra-01","cidade":"Belém","combustivel":"gasolina_comum","litros":20}` para `POST /api/postos/A/reservas`. Com o saldo esgotado, o retorno inclui alternativas ordenadas com saldo suficiente. Sem alternativas, diminua a quantidade ou tente outra cidade. Para confirmar, envie um novo pedido ao posto escolhido. Não há débito parcial ou troca automática.
4. Envie `{"indisponivel":true}` ou `{"latencia_ms":1500}` para `PUT /api/postos/D/controle`. Essa rota substitui os dois parâmetros. Campos omitidos voltam aos padrões de disponibilidade e atraso zero.
5. Faça `GET /api/consultas/combinar?cidade=Belem&combustivel=gasolina_comum&estrategia=concorrente`. Confira `indisponiveis`, `tentativas`, `tempo_ms` e `circuito`. A consulta tem limite de 1 s por tentativa e uma repetição. Após duas falhas, OPEN bloqueia consultas ao posto por 5 s. Uma cidade sem cobertura não abre o circuito.
6. Restaure D com `{"indisponivel":false,"latencia_ms":390}`. Após a pausa, HALF-OPEN permite uma única consulta de teste. Em caso de sucesso o retorno indica CLOSED. Em caso de falha volta a OPEN. Ajuste `TIMEOUT_POSTO_S` e `PAUSA_CIRCUITO_S` no ambiente ao executar o agregador separadamente.

## Semântica dos pedidos

Por cidade e combustível, A começa com 32 L e desconto de R$ 0,30/L e B com 86 L e desconto de R$ 0,20/L. Os lotes de C e D começam concluídos, ambos com saldo zero. As duas redes continuam no ranking somente para consulta do preço normal. A compra antecipada é uma reserva simulada, sem pagamento. A reserva confirmada permanece até o reinício do posto. Use um processo por posto, pois a memória e o lock são locais. O histórico, os saldos e a deduplicação não sobrevivem ao reinício.

O identificador é exclusivo por posto. A mesma requisição devolve o recibo original, inclusive para recusas. Mudar os dados mantendo o identificador gera HTTP 409. Em caso de timeout de escrita o resultado é incerto. Consulte o histórico ou repita o mesmo identificador no mesmo posto antes de decidir por outro. Não há retry automático de compras. O circuito protege as consultas de preços.

O preço do CSV é o preço normal. O ranking usa `preco`, com desconto apenas enquanto `promocao_ativa` for verdadeira. Em Belém, 16 L de gasolina comum no Horizonte custam R$ 89,44 em vez de R$ 94,24. Após o último litro, a consulta volta a indicar R$ 5,89/L e cada recibo anterior mantém o valor reservado. Lotes concluídos não aceitam novas reservas nem aparecem como alternativa. Valores de estoque em consultas e sugestões podem mudar até a confirmação.

## Trabalho 2 · Protocolo e tolerância a falhas

Escolhemos REST sobre HTTP com JSON. É possível inspecionar cada troca de mensagens e testar os endpoints separadamente com o navegador ou um cliente HTTP. O frontend envia a consulta ao agregador pelo proxy do Vite. O agregador abre conexões HTTP para quatro processos em portas distintas. Cada processo lê seu CSV e mantém seu próprio estado. No laboratório padrão o agregador recebe em 8000 e os postos em 6001 a 6004.

Exemplo de consulta direta ao serviço A, usando GET em `/api/consulta?cidade=Belem&combustivel=gasolina_comum`. O POST na mesma rota aceita os mesmos campos como objeto JSON. Exemplo de resposta do laboratório antes das reservas:

```json
{"posto":"A","nome":"Horizonte","endereco":"Avenida Exemplo, 100","data_coleta":"2026-12-14","preco_normal":5.89,"preco":5.59,"desconto_por_litro":0.30,"promocao_ativa":true,"status":"sucesso","capacidade_litros":32,"litros_disponiveis":32}
```

### Decisões do experimento

- A maior latência nominal é 390 ms. O limite de 1.000 ms por tentativa deixa 610 ms para rede e escalonamento e distingue o atraso induzido de 1.500 ms. O agregador encerra a espera. O serviço remoto pode concluir a leitura mais tarde.
- Há uma repetição automática após 100 ms em timeout, indisponibilidade, falha de transporte ou HTTP 408, 429 e 5xx. A pausa curta permite recuperação transitória sem duplicar imediatamente a carga. O orçamento nominal é 2,1 s por posto, mais escalonamento. Em sequência, quatro falhas podem consumir cerca de 8,4 s. No modo concorrente as esperas se sobrepõem.
- Erros de validação, demais respostas 4xx e ausência de cobertura não recebem retry. Reservas ficam fora da repetição automática para evitar compras duplicadas.
- Dois erros temporários na mesma consulta abrem o circuito individual por 5 s. Esse intervalo permite observar chamadas bloqueadas durante a apresentação. Após a pausa somente uma sondagem é permitida. Uma nova falha reabre o circuito. Um serviço que responde sem cobertura também está acessível.
- O agregador registra `logs/consultas.jsonl`, com rotação em 5 MB e três cópias. Cada linha inclui início em UTC, posto, ID comum às tentativas daquele posto, duração em ms, status, mensagem, número da tentativa e estados anterior e posterior. Um bloqueio tem tentativa zero e nenhuma chamada HTTP. O arquivo é local e não entra no Git.

### Demonstração em sala

1. Inicie `python -m scripts.web_local` e o frontend. Em Simulador, compare os modos com quatro respostas.
2. Marque Desligar em um posto, escolha retorno em 5 s e aplique. Consulte imediatamente. Confira o aviso com o nome do posto, as três ofertas e as duas tentativas.
3. Consulte novamente durante a pausa. A chamada aparece bloqueada. Após 5 s contados da abertura, consulte e confira HALF-OPEN seguido de CLOSED. A opção manual mantém a falha até desmarcar e aplicar. São ajustes a enviar, não um monitor automático.
4. Com Desligar desmarcado, aplique 1.500 ms. Consulte e verifique timeout. Restaure o atraso original, espere o circuito liberar a sondagem e consulte novamente.
5. Execute `python -m scripts.experimento_http` com os quatro postos disponíveis. O roteiro inclui atraso, bloqueio, recuperação e indisponibilidade de D por 5 s. Abra `resultados/demo/http.html` e confira os dados em `resultados/demo/http.json`. No PowerShell, use `Get-Content logs/consultas.jsonl -Tail 20 -Encoding utf8`.
