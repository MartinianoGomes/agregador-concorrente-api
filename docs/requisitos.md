# 8. Requisitos funcionais e não funcionais

**Abastece Norte · Trabalho 2 de Sistemas Distribuídos · UNIFESSPA/FACSI · Grupo III**

O sistema compara preços de combustíveis em quatro redes da Região Norte e permite simular reservas de lotes promocionais. Os critérios abaixo se aplicam à aplicação Web conectada ao agregador. A prévia offline fica fora dos testes de integração. A demonstração usa preços fictícios e não realiza pagamentos.

## 8.1 Requisitos funcionais

| ID | Requisito | Critério de aceitação |
| --- | --- | --- |
| RF01 | O sistema deverá oferecer uma interface Web para consultar ofertas, simular falhas e acompanhar reservas. | O usuário consegue abrir Ofertas, Simulador e Pedidos pelo menu do navegador. |
| RF02 | O frontend deverá enviar cidade, combustível e estratégia de consulta ao agregador. | Ao escolher Belém, gasolina comum e modo concorrente, o navegador envia os três valores a `/api/consultas/combinar`. |
| RF03 | O agregador deverá consultar os postos A, B, C e D, respeitando o estado de cada circuito. | Com os circuitos fechados e os postos disponíveis, há quatro chamadas e uma resposta identificada por posto. |
| RF04 | O sistema deverá trocar solicitações e respostas de consulta por REST/JSON. | Uma consulta por HTTP retorna JSON com identificador, status e preço em caso de sucesso. O mesmo contrato é usado pelos quatro postos. |
| RF05 | O agregador deverá ordenar os preços por litro do menor para o maior e identificar o menor preço vigente. | Em Belém, a gasolina comum em A passa de R$ 5,89 para R$ 5,59/L. Ao esgotar o lote, A volta ao preço normal e B assume a primeira posição se ainda tiver saldo. |
| RF06 | O sistema deverá identificar cada posto sem oferta e informar o motivo. | O usuário distingue indisponibilidade, timeout, circuito bloqueado e ausência de cobertura na cidade. |
| RF07 | A interface deverá apresentar as ofertas válidas mesmo se outros postos falharem. | Com B e C indisponíveis, a tela informa a falha de ambos e preserva as ofertas de A e D. Sem respostas válidas, mostra “Sem ofertas”. |
| RF08 | O simulador deverá permitir alterar e remover o atraso artificial de cada posto durante a execução. | Aplicar 1.500 ms em D causa timeout. Restaurar 390 ms permite nova resposta após a pausa do circuito. |
| RF09 | O backend deverá repetir consultas com falha temporária. | Após um timeout, há uma segunda tentativa com intervalo de 100 ms. Uma resposta sem cobertura encerra a consulta sem retry. |
| RF10 | O agregador deverá registrar tempos, tentativas, falhas e recuperação por posto. | Em `logs/consultas.jsonl`, o ID relaciona as tentativas do posto com horário UTC, duração, status e estados do circuito. |
| RF11 | O simulador deverá permitir desligar e reativar cada posto manualmente ou programar seu retorno. | É possível aplicar e desfazer a opção Desligar sem reiniciar os processos. O retorno automático permite 5, 15 ou 30 segundos. |
| RF12 | O agregador deverá suspender consultas a postos com falhas recorrentes e testar sua recuperação. | Após duas falhas temporárias, o circuito abre. Durante a pausa, o registro indica zero tentativas. Na primeira consulta posterior, uma sondagem bem-sucedida fecha o circuito. |
| RF13 | O sistema deverá comparar as estratégias sequencial e concorrente para a mesma cidade e combustível. | A comparação exibe o tempo medido em cada execução, o número de ofertas e os bloqueios de cada estratégia. |
| RF14 | A interface deverá identificar o posto, o endereço, a coleta e o preço por litro. | Só lotes ativos mostram preço anterior, desconto e saldo. Lotes concluídos exibem preço normal e aviso informativo, sem reserva. |
| RF15 | O sistema deverá reservar litros e oferecer alternativas quando o saldo for insuficiente. | Um pedido individual recusado não desconta litros. Quando houver outras ofertas com saldo suficiente, o usuário poderá escolher outro posto e confirmar o novo valor. |
| RF16 | O sistema deverá simular pedidos simultâneos e exibir o histórico por posto. | Com 32 L iniciais em A, três pedidos de 16 L resultam em duas aprovações e uma recusa. O histórico mostra saldos de 16, 0 e 0 L. |
| RF17 | O simulador deverá comparar rodadas com diferentes números de usuários e atrasos de rede. | Com 10 usuários, execute duas rodadas com 0 e 800 ms de ida e volta. A tela compara as médias e discrimina respostas completas, parciais, vazias e falhas. |

## 8.2 Requisitos não funcionais

| ID | Atributo e requisito | Critério de aceitação |
| --- | --- | --- |
| RNF01 | **Independência das camadas.** Frontend e agregador deverão executar em processos separados. | É possível reiniciar a interface sem perder as reservas mantidas nos postos. |
| RNF02 | **Isolamento dos serviços.** Cada posto deverá executar em processo próprio, com porta, CSV e estoque independentes. | Os quatro processos atendem em portas distintas. Alterar o saldo ou a latência de A não altera os valores de B, C ou D. |
| RNF03 | **Interoperabilidade.** A comunicação entre componentes deverá usar HTTP e JSON em UTF-8. | Um cliente HTTP externo consegue consultar o agregador e os postos diretamente, preservando acentos de cidades como Belém. |
| RNF04 | **Limite de espera.** Na configuração de demonstração, cada tentativa de consulta deverá expirar após 1.000 ms. | Com uma repetição e uma pausa de 100 ms, o orçamento nominal por posto é 2.100 ms, além do custo de execução e escalonamento. |
| RNF05 | **Disponibilidade parcial.** A falha de um posto deverá ficar isolada dos demais. | Com D indisponível e os outros postos saudáveis, o agregador retorna HTTP 200 com três ofertas e o motivo da falha de D. |
| RNF06 | **Reprodutibilidade.** Os experimentos deverão permitir repetir os cenários e inspecionar as medições. | O comando `python -m scripts.experimento_http` gera `resultados/demo/http.html` e `resultados/demo/http.json` com os resultados por cenário. |
| RNF07 | **Consistência do estoque.** A verificação e a baixa deverão ocorrer em uma única operação protegida por posto. | A soma dos litros aprovados não ultrapassa o saldo inicial, mesmo sob concorrência. Não há saldo negativo ou baixa parcial. |
| RNF08 | **Idempotência.** Durante a execução do posto, repetir o mesmo pedido não deverá descontar o estoque duas vezes. | Repetir o mesmo identificador e conteúdo devolve o recibo original. Alterar os dados com o mesmo identificador no mesmo posto retorna HTTP 409. |

## Verificação dos controles de falha

Use o [roteiro de execução e o contrato REST](reservas.md). Comece com os quatro serviços ativos, em Belém, com gasolina comum. No **Simulador**, cada mudança exige **Aplicar** no posto escolhido e uma nova consulta para observar o efeito.

| Cenário | Ativação | Desativação e verificação |
| --- | --- | --- |
| Funcionamento normal | Desmarque Desligar e aplique os atrasos iniciais de A, B, C e D, respectivamente 180, 320, 240 e 390 ms. | Verifique quatro ofertas. Para eliminar a latência artificial, aplique 0 ms no posto desejado. |
| Atraso excessivo | Em D, aplique 1.500 ms e consulte. | Restaure 390 ms. Se o circuito abriu, aguarde 5 s desde a abertura e consulte novamente. |
| Falha manual | Marque Desligar, escolha Manual, aplique e consulte. | Desmarque Desligar, aplique e consulte após a pausa do circuito. |
| Falha temporária | Marque Desligar, selecione o retorno em 5 s, aplique e consulte imediatamente. | O serviço volta sozinho. Consulte após o fim do prazo de indisponibilidade e da pausa do circuito. Confirme a recuperação nos registros. |

Os controles representam ajustes a enviar. O resultado da última consulta indica o estado observado. Durante uma pausa, o posto pode já estar ativo e ainda não ter recebido a sondagem. O estoque e a deduplicação ficam em memória até o reinício de cada posto.
