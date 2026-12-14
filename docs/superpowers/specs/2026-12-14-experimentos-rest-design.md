# Design: Experimentos do Trabalho 2 contra o backend REST

Branch: `feature/experimentos-rest` (criada a partir de
`feature/simulacao-falhas-e-registro-eventos`, porque depende de `/api/simulacao`,
`/api/eventos` e `/api/postos/estado`, que ainda não estão na `main`).

## Intenção

O enunciado do Trabalho 2 (§9) exige 6 experimentos, com tabelas, ao menos 3
gráficos, análise das falhas e discussão da recuperação. Os 5 experimentos atuais
são do Trabalho 1: falam TCP com o agregador antigo. Faltam os experimentos contra
o backend REST e, em especial, o de Circuit Breaker e o de recuperação, que são
inéditos. Os resultados devem ficar salvos no repositório, para alimentar o
relatório experimental.

## Objetivos

- Seis experimentos executáveis, cada um com `python -m experimentos.rest.exp_N_...`:
  1. Funcionamento normal.
  2. Latência da rede.
  3. Serviço indisponível.
  4. Falhas recorrentes e Circuit Breaker.
  5. Múltiplas requisições simultâneas.
  6. Recuperação do serviço.
- Um `executar_todos` que roda os seis em sequência.
- Resultados em `resultados/rest/`: um JSON por experimento (dados brutos,
  estatísticas, configuração usada e trechos do registro de eventos), PNGs e a
  tabela de cada um em Markdown.
- Os experimentos sobem e derrubam sozinhos os 4 postos HTTP e o backend, como
  processos independentes, em portas próprias (backend 7100, postos 7101–7104).
- Executar de verdade o conjunto completo e deixar os resultados salvos.

## Não objetivos

- Alterar os experimentos do Trabalho 1 (TCP) ou seus resultados.
- Alterar o backend. Se um experimento revelar um defeito, ele é corrigido à parte,
  com teste, e relatado.
- Escrever o relatório experimental (os dados, tabelas e gráficos saem prontos; a
  análise textual é do grupo, mas eu resumo os achados ao final).
- Testar o frontend.

## Anti-objetivos

- Deixar processos ou portas ocupadas depois de uma execução (mesmo com Ctrl+C ou erro).
- Subir em porta já em uso ou matar processo que o experimento não iniciou.
- Medições que mudam o comportamento padrão do backend sem declarar: os experimentos
  usam a configuração padrão (timeout 5 s, 3 tentativas, espera 0,2 s, circuito
  abre com 3 falhas e espera 10 s) e gravam essa configuração no JSON.

## Restrições

- Sem dependência nova (`matplotlib`, `httpx` e `pytest` já estão no `requirements.txt`).
- Reaproveitar `experimentos/_comum.py` (estatísticas, tabela, gráficos, validação dos
  dados). A única alteração nele: `salvar_json` e `salvar_fig` ganham um parâmetro
  opcional `pasta`, com o padrão atual (`resultados/`), sem quebrar os scripts existentes.
- Nenhum `git add`, `commit` ou `push` feito pelo assistente.

## Abordagens consideradas

1. **Pacote `experimentos/rest/` com processos reais. ESCOLHIDA.** Mede comunicação
   real entre componentes independentes, que é o que o enunciado pede (§5), e permite
   matar e reiniciar um posto de verdade (Exp. 3 e 6).
2. Tudo em processo, com `TestClient` e postos falsos (`MockTransport`): rápido e
   determinístico, mas não mede rede nem processo; não serve como experimento.
3. Adaptar os scripts TCP existentes: o agregador TCP não tem retry, breaker nem
   simulação em tempo de execução.

## Design

### 1. Infraestrutura (`experimentos/rest/_ambiente.py`)
- `AmbienteRest(latencia_ms=0, ativos=A..D, tag, cb_espera_s=None)` (context manager):
  - Sobe 4 postos (`python -m src.api.services.posto_http`, portas 7101–7104) e o
    backend (`python -m src.api.main`, porta 7100) com variáveis de ambiente próprias:
    `PORT`, `POSTO_A_URL..POSTO_D_URL`, `EVENTOS_LOG_PATH=resultados/rest/logs/<tag>_eventos.jsonl`.
  - Recusa subir se alguma porta já estiver em uso; espera `/health` de cada processo;
    ao sair (ou em erro), encerra só os processos que iniciou.
  - `parar_posto(nome)` e `iniciar_posto(nome)` (mesma porta e mesmo CSV): matar e
    reiniciar um posto de verdade, sem tocar no backend.
- Métodos de uso: `consultar(cidade, combustivel, estrategia) -> dict` (GET
  `/api/consultas/combinar`), `simular(postos, indisponivel=None, latencia_ms=None)`,
  `estados()` (`/api/postos/estado`), `eventos(desde=...)` (lê o JSONL) e
  `pid_backend`.
- **Tempo por posto:** a resposta da API só traz o `tempo_ms` total. Como as
  consultas dos experimentos 1 a 4 e 6 são feitas uma de cada vez, o tempo individual
  de cada serviço vem dos eventos `tentativa` gravados durante aquela consulta
  (fatiando o JSONL antes e depois dela).

### 2. Os seis experimentos (padrão: Belém, gasolina comum, como no Trabalho 1)
1. **Normal:** 10 rodadas de cada estratégia, depois de uma de aquecimento.
   Registra tempo total, tempo individual de cada posto e número de resultados.
   Gráficos: tempo por posto e total (sequencial × concorrente), boxplot dos totais.
2. **Latência:** atrasos 0, 250, 500, 1000, 2000, 4000 e 8000 ms, em dois cenários
   (só o posto D; todos os postos), nas duas estratégias, 3 rodadas por ponto.
   Mostra o corte pelo timeout de 5 s (D com 8 s não é esperado). Gráficos: tempo ×
   latência por cenário (com linha do timeout) e speedup.
3. **Serviço indisponível:** três cenários nas duas estratégias: (A) D indisponível
   antes da consulta; (B) D é **encerrado como processo durante** a consulta (os
   postos têm 1,5 s de atraso para dar tempo); (C) D "pendurado" (atraso maior que o
   timeout). Verifica, com PASS/FAIL: a aplicação responde 200, os outros três
   postos respondem, o resultado é parcial, a falha de D aparece em `indisponiveis` e
   o evento de falha foi registrado. Gráficos: status por cenário e tempos.
4. **Falhas recorrentes e Circuit Breaker:** D indisponível (simulado) e 8 consultas
   seguidas. Registra, por consulta: tempo, status de D, estado do circuito e
   tentativas de D. Depois restaura D, espera o tempo do circuito e consulta de novo.
   Verifica: o circuito abre na terceira consulta com falha, as consultas seguintes
   são recusadas rapidamente, o circuito passa por HALF-OPEN e volta a CLOSED.
   Gráfico: linha do tempo das consultas (tempo × consulta, com o estado do circuito).
5. **Simultâneas:** 1, 5, 10, 20 e 50 clientes em paralelo, cada um fazendo 5
   consultas, nas duas estratégias, com 200 ms de atraso em todos os postos (para a
   comparação ser significativa). Registra tempo médio, p95, vazão e falhas.
   Gráficos: tempo médio, p95 e vazão × clientes.
6. **Recuperação:** D é encerrado como processo; 3 consultas (circuito abre, resultado
   parcial); D é **reiniciado** sem reiniciar o backend; consultas a cada 1 s até D
   voltar. Registra o tempo de recuperação, a sequência de estados do circuito e
   confirma que o PID do backend não mudou. Gráfico: linha do tempo do status de D.

### 3. Saídas (`resultados/rest/`)
`exp_N_<nome>.json` (dados brutos, estatísticas, `config`, ambiente e trechos do
registro de eventos), `exp_N_<nome>_*.png` e `exp_N_<nome>_tabela.md`. Os logs de
processo e os JSONL completos de eventos ficam em `resultados/rest/logs/` (ignorada
pelo git). `executar_todos` ainda grava `resultados/rest/RESUMO.md` reunindo as tabelas.

### 4. Opções e testes
- Todos aceitam `--cidade`, `--combustivel`, `--rodadas` e `--rapido` (menos
  rodadas e menos pontos, para conferir o funcionamento em poucos minutos).
- Testes unitários (`tests/test_experimentos_rest.py`, sem subir processos): fatiar
  eventos por consulta, tempo por posto a partir de eventos, classificação de cenário
  (PASS/FAIL), estado do circuito ao longo da linha do tempo, escolha das portas.
- Verificação: rodar cada experimento com `--rapido`, depois o conjunto completo, e
  conferir que nenhuma das portas 7100–7104 ficou ocupada.

## Decisões minhas (para você conferir)
- Portas 7100–7104 (o TCP usa 7000–7004; o uso manual, 6001–6004 e 8000).
- Os parâmetros de cada experimento (rodadas, níveis de atraso, 8 consultas no
  Exp. 4, 50 clientes no Exp. 5, 200 ms de base) e a configuração padrão do backend.
- Exp. 3 e 6 usam **morte real de processo**, além da simulação.
- Os JSONs e PNGs em `resultados/rest/` ficam versionáveis (a pasta não está no
  `.gitignore`); só os logs ficam de fora.

## Fica para quem implementa
Nomes internos, cores e formatação dos gráficos (seguindo o estilo de `_comum.py`).
