from pathlib import Path
import csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path(__file__).resolve().parent
SAIDA = BASE / "graficos"
SAIDA.mkdir(exist_ok=True)

with (BASE / "medicoes.csv").open(encoding="utf-8") as arquivo:
    dados = list(csv.DictReader(arquivo))

def tempo(cenario):
    return float(next(
        linha["tempo_ms"]
        for linha in dados
        if linha["cenario"] == cenario
    ))

plt.rcParams.update({
    "figure.dpi": 120,
    "savefig.dpi": 200,
    "font.size": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
})

def salvar(nome):
    plt.tight_layout()
    plt.savefig(SAIDA / nome, bbox_inches="tight")
    plt.close()

# 1. Latência: execuções observadas
rotulos = ["Normal", "Atraso 1", "Atraso 2", "Atraso 3"]
valores = [
    tempo("sem_atraso"),
    tempo("atraso_500ms_teste_1"),
    tempo("atraso_500ms_teste_2"),
    tempo("atraso_500ms_teste_3"),
]

plt.figure(figsize=(9, 5))
barras = plt.bar(rotulos, valores, color=["#25836B"] + ["#DA8E35"] * 3)
plt.bar_label(barras, fmt="%.1f ms", padding=4)
plt.ylabel("Tempo total da consulta (ms)")
plt.title("Impacto da latência artificial no tempo de resposta")
plt.ylim(0, max(valores) * 1.16)
salvar("01_comparacao_latencia.png")

# 2. Tempo individual dos serviços, com atraso no D
postos = ["A", "B", "C", "D"]
tempos = [11.9, 12.1, 11.6, 518.0]

plt.figure(figsize=(9, 5))
barras = plt.bar(postos, tempos, color=["#25836B"] * 3 + ["#C45445"])
plt.bar_label(barras, fmt="%.1f ms", padding=4)
plt.xlabel("Serviço")
plt.ylabel("Tempo de resposta (ms)")
plt.title("Tempo individual dos quatro serviços")
plt.ylim(0, 600)
salvar("02_tempo_por_servico.png")

# 3. Circuit breaker: falhas consecutivas
etapas = ["Inicial", "Falha 1", "Falha 2", "OPEN", "Recuperado"]
falhas = [0, 1, 2, 3, 0]

plt.figure(figsize=(9, 5))
plt.plot(etapas, falhas, marker="o", linewidth=2.5, color="#346E9C")
plt.axhline(3, color="#C45445", linestyle="--",
            label="Limite de abertura: 3 falhas")
plt.yticks([0, 1, 2, 3])
plt.ylabel("Falhas consecutivas")
plt.title("Comportamento observado do circuit breaker do Posto D")
plt.legend()
plt.grid(axis="y", alpha=0.2)
salvar("03_circuit_breaker.png")

# 4. Consultas simultâneas
plt.figure(figsize=(8, 5))
barras = plt.bar(
    ["Completas", "Incompletas"],
    [20, 0],
    color=["#25836B", "#C45445"],
    width=0.5
)
plt.bar_label(barras, padding=4)
plt.ylabel("Quantidade de consultas")
plt.title("20 consultas simultâneas: resultado observado")
plt.ylim(0, 24)
plt.figtext(0.5, 0.01, "Tempo total do lote: 168,2 ms",
            ha="center", fontsize=10)
salvar("04_clientes_simultaneos.png")

print("Gráficos gerados em:", SAIDA)
for arquivo in sorted(SAIDA.glob("*.png")):
    print(" -", arquivo.name)
