# Resumo dos experimentos REST

Cidade: Belém · Combustível: gasolina_comum · Modo rápido: True

## Experimento 1 — Funcionamento normal (REST)

| Estratégia | Posto A (ms) | Posto B (ms) | Posto C (ms) | Posto D (ms) | Total médio (ms) | Desvio | p95 |
|---|---|---|---|---|---|---|---|
| Sequencial | 6.9 | 7.8 | 11.07 | 12.13 | 48.0 | 19.22 | 70.1 |
| Concorrente | 20.0 | 20.77 | 22.73 | 24.27 | 34.87 | 7.23 | 43.2 |


_Duração: 23 s_

## Experimento 2 — Latência da rede (REST)

| Cenário | Latência (ms) | Seq. (ms) | Conc. (ms) | Speedup | Resultado |
|---|---|---|---|---|---|
| Só o posto D | 0 | 49.8 | 43.2 | 1.15 | completo |
| Só o posto D | 1000 | 1042.5 | 1039.5 | 1.0 | completo |
| Só o posto D | 8000 | 5034.0 | 5028.1 | 1.0 | parcial (D fora) |
| Todos os postos | 0 | 32.6 | 26.3 | 1.24 | completo |
| Todos os postos | 1000 | 4066.1 | 1041.9 | 3.9 | completo |
| Todos os postos | 8000 | 20088.0 | 5052.6 | 3.98 | parcial (A,B,C,D fora) |


_Duração: 71 s_

## Experimento 3 — Serviço indisponível (REST)

| Cenário | Estratégia | Tempo (ms) | Posto D (ms) | Parcial | Falha registrada | Veredito |
|---|---|---|---|---|---|---|
| D indisponível antes da consulta | Sequencial | 672.0 | 23.6 | sim | sim | PASS |
| D indisponível antes da consulta | Concorrente | 641.0 | 35.7 | sim | sim | PASS |
| processo de D encerrado durante a consulta | Sequencial | 11359.0 | 6158.3 | sim | sim | PASS |
| processo de D encerrado durante a consulta | Concorrente | 1578.0 | 498.4 | sim | sim | PASS |
| D pendurado (8 s > timeout de 5 s) | Sequencial | 5047.0 | 5010.8 | sim | sim | PASS |
| D pendurado (8 s > timeout de 5 s) | Concorrente | 5047.0 | 5014.3 | sim | sim | PASS |


_Duração: 55 s_

## Experimento 4 — Falhas recorrentes e Circuit Breaker (REST)

| Consulta | Tempo (ms) | Status de D | Tentativas de D | Circuito de D |
|---|---|---|---|---|
| 1 | 642.5 | indisponivel | 3 | closed |
| 2 | 705.9 | indisponivel | 3 | closed |
| 3 | 712.1 | indisponivel | 3 | open |
| 4 | 44.9 | indisponivel | 0 | open |
| 5 | 21.5 | indisponivel | 0 | open |
| 6 | 21.5 | indisponivel | 0 | open |
| 7 | 23.0 | indisponivel | 0 | open |
| 8 | 22.1 | indisponivel | 0 | open |
| 9 | 30.4 | sucesso | 1 | closed |


Veredito: **PASS**

_Duração: 22 s_

## Experimento 5 — Múltiplas requisições simultâneas (REST)

| Clientes | Estratégia | Consultas | Médio (ms) | p95 (ms) | Vazão (cons/s) | Falhas |
|---|---|---|---|---|---|---|
| 1 | Sequencial | 2 | 896.16 | 896.37 | 1.12 | 0 |
| 1 | Concorrente | 2 | 253.86 | 255.64 | 3.93 | 0 |
| 5 | Sequencial | 10 | 1074.87 | 1150.01 | 4.57 | 0 |
| 5 | Concorrente | 10 | 351.93 | 453.68 | 11.85 | 0 |
| 10 | Sequencial | 20 | 1147.16 | 1229.15 | 8.26 | 0 |
| 10 | Concorrente | 20 | 784.73 | 992.7 | 11.07 | 0 |


_Duração: 67 s_

## Experimento 6 — Recuperação do serviço (REST)

| Fase | t (s) | Tempo (ms) | Status de D | Circuito de D |
|---|---|---|---|---|
| D fora | 6.81 | 6738.1 | indisponivel | closed |
| D fora | 13.59 | 6749.1 | indisponivel | closed |
| D fora | 20.44 | 6815.6 | indisponivel | open |
| D reiniciado | 25.19 | 59.0 | sucesso | closed |


Veredito: **PASS**

_Duração: 49 s_
