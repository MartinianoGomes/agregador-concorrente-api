# Testes de carga, rede e reservas

[Relatório em PDF](../resultados/carga/relatorio.pdf) · [Versão HTML](../resultados/carga/relatorio.html) · [Resumo em JSON](../resultados/carga/resumo.json) · [Consultas](../resultados/carga/consultas.csv) · [Reservas](../resultados/carga/reservas.csv)

## Demonstração no navegador

1. Na pasta da API, execute `python -m scripts.web_local`. Na pasta do frontend, use `npm ci` e `npm run dev`. Abra o endereço do Vite e selecione Belém, gasolina comum e estratégia concorrente.
2. Entre em **Simulador**. Em **Teste de carga**, escolha 10 usuários, rede de 0 ms e clique em **Iniciar teste**. Repita com 300 e 800 ms. O gráfico compara até cinco rodadas da sessão. Os testes de consulta não consomem litros.
3. Com 5 usuários e 0 ms de rede, ajuste o posto D para 1.500 ms em **Controle dos postos** e clique em **Aplicar**. Faça uma rodada. Observe as consultas parciais, os timeouts e os retries. Repita antes de 5 s para observar as chamadas bloqueadas.
4. Restaure D para 390 ms e aplique. Após 5 s da abertura, teste com um usuário para observar a sondagem. Volte a 10 usuários para conferir a recuperação. Os limites se aplicam por tentativa de consulta ao posto.
5. Para testar estoque, entre em **Ofertas** com o Horizonte ainda com 32 L. Selecione **Reservar**, informe 2 L e escolha 30 participantes. Clique em **Disputar com 30 pedidos**. Confira os saldos e a alternativa no Tapajós. Essa ação altera o estoque compartilhado do laboratório.

A tela inicia uma requisição por usuário, com uma espera simulada antes do envio e outra após o retorno. O navegador pode limitar o número de conexões por origem. Os tempos incluem essa fila. **Interromper** cancela as requisições do navegador e descarta a rodada. O agregador pode concluir operações já iniciadas. `?demo` e o HTML avulso usam a simulação da aba, sem tráfego HTTP aos postos.

Na verificação da tela conectada pelo Edge, a rodada de 100 usuários com 800 ms de rede teve 100 consultas completas, média de 4.448 ms, P95 de 7.417 ms e máximo de 7.784 ms. Não houve requisições de reserva. Os saldos continuaram em 32 L e 86 L. Essa rodada do navegador é separada das medições com clientes Python descritas a seguir.

## Clientes HTTP independentes

Na raiz da API, com Python 3.10 ou superior e as portas 8200 e 6201 a 6204 livres, execute um comando por vez.

```powershell
python -m unittest tests.test_promocoes tests.test_indisponibilidade tests.test_carga_http -v
python -m experimentos.carga_http
```

A suíte de laboratório e o experimento usam a biblioteca padrão. O comando de carga cria cinco processos isolados, prepara CSVs fictícios temporários e encerra esses processos ao terminar. O frontend pode continuar aberto nas portas normais. Não execute ao mesmo tempo outro experimento que use as portas de teste. No frontend, `npm test` com Node.js 24 testa métricas, simultaneidade, cancelamento e circuitos da prévia.

| Condição | Execução | O que observar |
| --- | --- | --- |
| Carga normal | 3 rodadas de 1, 10, 25, 50 e 100 clientes | Cobertura, média, P95 e respostas HTTP 200 por segundo |
| Rede do cliente | 10 usuários, 3 rodadas por atraso de 100, 300 e 800 ms | Comparar com os 10 clientes sem espera adicional |
| Latência de serviço | D com 800 ms, 3 rodadas de 10 clientes | Efeito de um posto lento no tempo do agregador |
| Falha dupla | A indisponível e D com 1.500 ms | B e C respondem. A e D abrem seus circuitos |
| Bloqueio e retorno | 10 clientes em cada etapa | Após a pausa, cada serviço aceita uma sondagem. A rodada seguinte volta à cobertura normal |
| Disputa de estoque | 50 clientes com pedidos individuais de 2 L em A | Verificar 16 aprovações, 34 recusas e o retorno ao preço normal |
| Confirmação tardia | B com 1.500 ms para uma reserva de 6 L | Após o HTTP 503, dez reenvios com o mesmo ID devem retornar um recibo único. Alterar os litros com esse ID deve produzir HTTP 409 |

Cada cliente usa uma thread e uma conexão HTTP própria. Os participantes aguardam uma barreira para iniciar a rodada juntos. A espera de rede é artificial, dividida entre ida e volta por cliente. O atraso do serviço é aplicado no próprio processo. O teste roda em loopback e não simula perda de pacotes. O limite de 1 s por consulta ao posto inclui espera por uma thread. As reservas do servidor local usam um timeout de conexão de 1,1 s. O experimento verifica a operação tardia no histórico antes de reenviar ao mesmo posto.

O servidor HTTP da biblioteca padrão passou a usar uma fila de aceitação de 128 conexões e até 80 threads para as chamadas bloqueantes aos postos. Os resultados originais de [Trabalho 2](../resultados/trabalho2/relatorio.pdf) registram uma configuração anterior. As medições deste suplemento não avaliam a variante FastAPI.

## Como ler os resultados

* As 718 consultas incluem as rodadas de carga, rede, falha, bloqueio, sondagem e recuperação. Aquecimento, validações de estoque, preparação e normalização dos circuitos são separados.
* O CSV de consultas usa uma linha por usuário. `total_ms` inclui o atraso de rede. `http_ms` mede a chamada ao agregador. `agregador_ms` mede a consulta aos postos. As colunas A a D registram o resultado, a duração e o estado do circuito. `http=0` indica ausência de resposta utilizável.
* Uma resposta HTTP 200 é completa com quatro ofertas, parcial com uma a três e vazia com zero. Os demais códigos contam como erros. A soma dessas quatro categorias é a quantidade de clientes da rodada. Uma consulta parcial pode incluir vários timeouts, repetições ou bloqueios.
* A média e o P95 consideram todas as consultas, inclusive falhas. O P95 seleciona a posição de 95% da amostra ordenada, arredondada para cima. A taxa de atendimento considera apenas respostas HTTP 200 e a soma das durações das rodadas.
* Os valores podem variar conforme o sistema e a carga local. A bateria verifica invariantes de estoque, falha e recuperação. Não exige um tempo máximo para a máquina inteira.

Os resultados digitais de carga são substituídos em `resultados/carga`. Para recriar apenas HTML e SVGs, use `python -m experimentos.relatorio_carga`. Para atualizar a cópia PDF, imprima o HTML em A4 sem cabeçalhos do navegador. Recrie a apresentação com `python -m scripts.materiais`.
