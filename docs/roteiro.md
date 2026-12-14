# Roteiro de apresentação · Abastece Norte

Divisão sugerida para os seis integrantes do README. Reservem cerca de 12 minutos, ajustando o tempo às orientações do professor. Os slides são apoio. As etapas práticas devem ser executadas no sistema conectado.

## Preparação

1. No diretório da API, com Python 3.10 ou superior, execute `python -m scripts.web_local`. Aguarde a inicialização dos cinco processos. Esse modo usa a biblioteca padrão. As portas 6001 a 6004 e 8000 devem estar livres.
2. No diretório do frontend, use Node.js 24, execute `npm ci` com antecedência e depois `npm run dev`. Abra o endereço indicado pelo Vite, normalmente `http://localhost:5173/`. Use a página inicial conectada, sem o parâmetro `?demo`.
3. Em outro terminal PowerShell na pasta da API, depois da primeira consulta, acompanhe as chamadas com o comando abaixo. Deixe a tela do navegador e o terminal lado a lado.

```powershell
Get-Content logs/consultas.jsonl -Tail 4 -Wait -Encoding utf8 |
  ForEach-Object { $_ | ConvertFrom-Json } |
  ForEach-Object { "$($_.inicio_utc) $($_.posto) $($_.evento) $($_.tentativa) $($_.status) $($_.tempo_ms) ms $($_.antes) -> $($_.depois)" }
```

4. No navegador, abra F12, Rede, Fetch/XHR e filtre por `combinar`. Prepare o relatório experimental e os slides. No HTML da apresentação, use as setas do teclado. F11 alterna a tela cheia.
5. Comece com A, B, C e D disponíveis e atrasos de 180, 320, 240 e 390 ms, respectivamente. Para repetir a disputa com estoque inicial, use uma demonstração nova ou outra cidade ainda sem pedidos.

## Divisão sugerida e sequência ao vivo

### 1 · Bruno · Objetivo e interface · 1 min

Apresente o problema e os casos de uso. Abra Ofertas, selecione Belém, gasolina comum e estratégia concorrente. Clique em Consultar preços. Mostre os quatro postos. Compare o preço normal riscado e o vigente em A e B. C e D exibem apenas o preço normal e o aviso de promoção concluída. Cobre os itens 5 e 8.

### 2 · Gustavo · Comunicação HTTP · 2 min

Mostre a arquitetura. Na aba Rede, abra a requisição POST para /api/consultas/combinar. Exiba o corpo, HTTP 200 e os campos resultados, indisponiveis e tempo_ms. No terminal dos servidores, identifique as quatro chamadas a /api/consulta. No log do agregador, identifique A, B, C e D pelos horários da mesma consulta. O navegador mostra apenas a chamada ao agregador. Para inspecionar o JSON de um posto, abra `http://127.0.0.1:6001/api/consulta?cidade=Belem&combustivel=gasolina_comum`. Cobre os itens 6 e 7.

### 3 · João Paulo · Latência e paralelismo · 2 min

No Simulador, use Comparar estratégias com quatro respostas por modo. Ajuste D para 850 ms, aplique e consulte. Mostre o tempo individual de D e o total. Restaure 390 ms e aplique. Explique por que a chamada mais lenta influencia a duração concorrente. Cobre o item 9.

### 4 · Ketly · Interrupção e resultado parcial · 2 min

Em D, marque Desligar, mantenha retorno Manual, aplique e consulte. Mostre a indicação de D indisponível e as três ofertas em Ofertas. Mostre no log a primeira tentativa e o retry. Deixe D desligado. A falha é controlada pelo serviço. O experimento 6 documenta o encerramento real do processo. Cobre os itens 10 e 11.

### 5 · Marília · Circuito e recuperação · 2 min

Mantenha D desligado e consulte. Se já transcorreram 5 s, uma sondagem falhará e reabrirá o circuito. Consulte imediatamente outra vez e mostre Chamada bloqueada, evento bloqueio e tentativa zero. No Simulador, desmarque Desligar em D, ajuste 390 ms e aplique. Aguarde 5 s desde a última abertura e consulte. Mostre HALF-OPEN → sucesso, CLOSED e quatro ofertas. Consulte de novo para mostrar o estado estável. Cobre os itens 12 e 13.

### 6 · Martiniano Gomes Barros Cirqueira Neto · Concorrência e conclusão · 3 min

Mostre a disputa no posto A em uma cidade com 32 L disponíveis. Em Belém, mostre o total por pedido de 16 L de gasolina comum, de R$ 94,24 por R$ 89,44. Dispute três pedidos. Confira duas economias de R$ 4,80, uma recusa, o retorno de A a R$ 5,89/L e a opção de reserva em B. Explique a seção crítica e a diferença entre consultas simultâneas e reservas concorrentes. Apresente o resultado dos 12 clientes, as 16 repetições e a troca de PID do posto D. Conclua destacando que uma resposta parcial preserva a consulta, mas pode omitir a oferta mais barata.

## Demonstração ampliada

Em Simulador, compare duas rodadas de dez usuários com 0 e 800 ms de rede. Mostre a média e o P95. Explique que o navegador pode enfileirar conexões. No [suplemento experimental](../resultados/carga/relatorio.pdf), compare as rodadas de 50 e 100 clientes com conexões independentes. Mostre quantas consultas continuaram parciais mesmo com HTTP 200.

Para demonstrar uma disputa maior, use outra cidade com os 32 L iniciais no Horizonte. Escolha 2 L por pedido e 30 participantes. No teste do navegador, 16 pedidos foram aprovados e 14 recusados. Abra a lista por ordem de chegada. O [guia de carga](carga.md) explica também como reproduzir a perda da confirmação e os dez reenvios do mesmo pedido.

## Se algo não ocorrer como previsto

Se D aparecer bloqueado depois de reativado, espere a pausa e consulte novamente. Se o agregador não responder, confira o terminal e o endereço do proxy. Se o controle retornar 403 na variante FastAPI, confira MODO_DEMO. Não use a prévia offline como evidência de integração. Se a rede local estiver indisponível, identifique os resultados históricos como registros, sem apresentá-los como execução ao vivo.
