# Experimento 5 — Múltiplas requisições simultâneas (REST)

| Clientes | Estratégia | Consultas | Médio (ms) | p95 (ms) | Vazão (cons/s) | Falhas |
|---|---|---|---|---|---|---|
| 1 | Sequencial | 2 | 896.16 | 896.37 | 1.12 | 0 |
| 1 | Concorrente | 2 | 253.86 | 255.64 | 3.93 | 0 |
| 5 | Sequencial | 10 | 1074.87 | 1150.01 | 4.57 | 0 |
| 5 | Concorrente | 10 | 351.93 | 453.68 | 11.85 | 0 |
| 10 | Sequencial | 20 | 1147.16 | 1229.15 | 8.26 | 0 |
| 10 | Concorrente | 20 | 784.73 | 992.7 | 11.07 | 0 |
