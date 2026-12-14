# Experimento 3 — Serviço indisponível (REST)

| Cenário | Estratégia | Tempo (ms) | Posto D (ms) | Parcial | Falha registrada | Veredito |
|---|---|---|---|---|---|---|
| D indisponível antes da consulta | Sequencial | 672.0 | 23.6 | sim | sim | PASS |
| D indisponível antes da consulta | Concorrente | 641.0 | 35.7 | sim | sim | PASS |
| processo de D encerrado durante a consulta | Sequencial | 11359.0 | 6158.3 | sim | sim | PASS |
| processo de D encerrado durante a consulta | Concorrente | 1578.0 | 498.4 | sim | sim | PASS |
| D pendurado (8 s > timeout de 5 s) | Sequencial | 5047.0 | 5010.8 | sim | sim | PASS |
| D pendurado (8 s > timeout de 5 s) | Concorrente | 5047.0 | 5014.3 | sim | sim | PASS |
