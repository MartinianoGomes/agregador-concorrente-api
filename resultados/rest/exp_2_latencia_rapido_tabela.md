# Experimento 2 — Latência da rede (REST)

| Cenário | Latência (ms) | Seq. (ms) | Conc. (ms) | Speedup | Resultado |
|---|---|---|---|---|---|
| Só o posto D | 0 | 49.8 | 43.2 | 1.15 | completo |
| Só o posto D | 1000 | 1042.5 | 1039.5 | 1.0 | completo |
| Só o posto D | 8000 | 5034.0 | 5028.1 | 1.0 | parcial (D fora) |
| Todos os postos | 0 | 32.6 | 26.3 | 1.24 | completo |
| Todos os postos | 1000 | 4066.1 | 1041.9 | 3.9 | completo |
| Todos os postos | 8000 | 20088.0 | 5052.6 | 3.98 | parcial (A,B,C,D fora) |
