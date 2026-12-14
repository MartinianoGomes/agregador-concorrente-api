"""Gera o relatório experimental (HTML + PDF) a partir de `resultados/rest/`.

Usa os resultados da execução completa quando existem; senão, os do modo rápido
(e o relatório declara qual foi usado em cada experimento).

Uso: python docs/relatorio/gerar_relatorio.py
"""

from __future__ import annotations

import base64
import html
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
RES = RAIZ / "resultados" / "rest"
SAIDA_HTML = RAIZ / "docs" / "relatorio" / "relatorio_experimental.html"
SAIDA_PDF = RAIZ / "docs" / "relatorio" / "relatorio_experimental.pdf"

NAVEGADORES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "msedge",
]


# ------------------------------------------------------------------ dados
def carregar(base: str) -> tuple[dict, str]:
    """Devolve (dados, nome do arquivo usado), preferindo a execução completa."""
    for nome in (base, f"{base}_rapido"):
        f = RES / f"{nome}.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8")), nome
    raise SystemExit(f"Resultado ausente: {base}. Rode python -m experimentos.rest.executar_todos")


def fmt(v: float | None, casas: int = 0) -> str:
    if v is None:
        return "—"
    s = f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def tabela_md(nome: str) -> str:
    linhas = [l for l in (RES / f"{nome}_tabela.md").read_text(encoding="utf-8").splitlines() if l.startswith("|")]
    cab = [c.strip() for c in linhas[0].strip("|").split("|")]
    corpo = [[c.strip() for c in l.strip("|").split("|")] for l in linhas[2:]]
    th = "".join(f"<th>{html.escape(c)}</th>" for c in cab)
    trs = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in l) + "</tr>" for l in corpo)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>"


def figura(arquivo: str, legenda: str, n: list[int]) -> str:
    n[0] += 1
    dados = base64.b64encode((RES / arquivo).read_bytes()).decode()
    return (
        f'<figure><img src="data:image/png;base64,{dados}" alt="{html.escape(legenda)}">'
        f"<figcaption>Figura {n[0]} — {html.escape(legenda)}</figcaption></figure>"
    )


def origem(nome: str, d: dict) -> str:
    if d.get("rapido"):
        return '<p class="nota">Dados do modo rápido (menos rodadas e pontos): valores indicativos.</p>'
    return ""


# ------------------------------------------------------------------ seções
def secoes() -> tuple[str, dict]:
    nfig = [0]
    usados = {}
    partes = []

    # Exp. 1
    d1, n1 = carregar("exp_1_normal"); usados["1"] = n1
    seq, con = d1["estatisticas_total"]["sequencial"], d1["estatisticas_total"]["concorrente"]
    ppost = d1["estatisticas_por_posto"]
    qtd = {e: [r["resultados"] for r in d1["brutos"][e]] for e in d1["brutos"]}
    qtd_txt = "; ".join(
        f"{'sequencial' if e == 'sequencial' else 'concorrente'}: {min(v)} a {max(v)} resultados por consulta"
        for e, v in qtd.items()
    )
    partes.append(f"""
<h2>4. Experimento 1 — Funcionamento normal</h2>
<p><b>Objetivo.</b> Medir o tempo de resposta com todos os serviços disponíveis, o tempo
individual de cada posto e o tempo total da consulta.</p>
<p><b>Procedimento.</b> Uma consulta de aquecimento descartada e {d1['rodadas']} consultas por
estratégia (sequencial e concorrente), {html.escape(d1['cidade'])} / {d1['combustivel']}, sem
atraso artificial.</p>
{origem(n1, d1)}
{tabela_md(n1)}
{figura(f'{n1}_tempos.png', 'Tempo médio por posto e total (esq.) e distribuição dos tempos totais (dir.)', nfig)}
<p><b>Análise.</b> Sem atraso, cada posto responde em poucos milissegundos e o tempo total médio
foi de {fmt(seq['media'], 1)} ms no sequencial e {fmt(con['media'], 1)} ms no concorrente.
Como o trabalho de cada posto é muito pequeno, o custo fixo da camada HTTP (serialização,
conexões e agendamento das tarefas assíncronas) domina e a diferença entre as estratégias é
pequena. No concorrente o tempo individual de cada posto aparece maior
(ex.: posto A {fmt(ppost['concorrente']['A']['media'], 1)} ms contra
{fmt(ppost['sequencial']['A']['media'], 1)} ms no sequencial) porque as quatro requisições
disputam o mesmo processo ao mesmo tempo; ainda assim o total fica próximo do posto mais lento,
e não da soma dos quatro. A vantagem do paralelismo aparece quando os serviços têm latência
(Experimento 2).</p>
<p><b>Quantidade de resultados recebidos.</b> Todas as consultas receberam preço dos quatro postos
({qtd_txt}), sem nenhum posto em <code>indisponiveis</code>: com todos os serviços disponíveis a
resposta é sempre completa.</p>
""")

    # Exp. 2
    d2, n2 = carregar("exp_2_latencia"); usados["2"] = n2
    niv = d2["niveis_ms"]
    m = d2["media_ms"]
    abaixo = [i for i, v in enumerate(niv) if v < 5000]
    i_max = abaixo[-1]
    i_top = len(niv) - 1
    sp_todos = m["todos"]["sequencial"][i_max] / m["todos"]["concorrente"][i_max]
    partes.append(f"""
<h2>5. Experimento 2 — Latência da rede</h2>
<p><b>Objetivo.</b> Observar o efeito de atrasos na comunicação e do timeout de 5 s.</p>
<p><b>Procedimento.</b> Atraso artificial de {', '.join(str(v) for v in niv)} ms, aplicado em tempo
de execução (<code>PUT /api/simulacao</code>) em dois cenários: só no posto D e em todos os
postos; {d2['rodadas']} rodada(s) por ponto e estratégia. Acima do timeout cada consulta falha e o
circuito abriria na 3ª falha; para medir só o efeito da latência, nesses pontos são feitas no
máximo 2 consultas, seguidas de uma consulta sem atraso que zera a contagem de falhas.</p>
{origem(n2, d2)}
{tabela_md(n2)}
{figura(f'{n2}_tempo.png', 'Tempo médio da consulta × latência artificial, com a linha do timeout de 5 s', nfig)}
{figura(f'{n2}_speedup.png', 'Speedup (sequencial / concorrente) × latência', nfig)}
<p><b>Análise.</b> Com atraso só no posto D, as duas estratégias ficam praticamente iguais: o
tempo total é dominado pelo posto mais lento em ambos os casos. Com atraso em todos os postos o
sequencial soma os quatro atrasos e o concorrente paga apenas um: com {niv[i_max]} ms por posto,
{fmt(m['todos']['sequencial'][i_max])} ms contra {fmt(m['todos']['concorrente'][i_max])} ms
(speedup {fmt(sp_todos, 2)}, próximo do limite teórico de 4 postos). Com {niv[i_top]} ms, acima do
timeout, o posto não é esperado: cada chamada é cortada em 5 s e a resposta sai parcial, com o
posto em <code>indisponiveis</code>. O concorrente fica em
{fmt(m['todos']['concorrente'][i_top])} ms (um timeout), enquanto o sequencial chega a
{fmt(m['todos']['sequencial'][i_top])} ms (quatro timeouts em série). O timeout limita o pior caso,
mas a estratégia concorrente é que impede que os limites se somem. O timeout não é repetido pelo
retry, para não multiplicar a espera.</p>
""")

    # Exp. 3
    d3, n3 = carregar("exp_3_indisponivel"); usados["3"] = n3
    r3 = d3["resultados"]
    t = lambda cen, est: next(r["tempo_ms"] for r in r3 if r["cenario"] == cen and r["estrategia"] == est)
    aprov = sum(r["veredito"] == "PASS" for r in r3)
    partes.append(f"""
<h2>6. Experimento 3 — Serviço indisponível</h2>
<p><b>Objetivo.</b> Verificar que a falha de um serviço não interrompe a aplicação.</p>
<p><b>Procedimento.</b> Três cenários, nas duas estratégias: (A) D indisponível antes da
consulta (simulação); (B) o processo de D é encerrado de verdade 0,5 s depois do início da
consulta, com 1,5 s de atraso em todos os postos para a consulta estar em andamento; (C) D
"pendurado" com 8 s de atraso. Critérios (PASS/FAIL): a API responde 200, A, B e C respondem com
sucesso, o resultado é parcial com D em <code>indisponiveis</code> e a falha de D aparece no
registro de eventos.</p>
{origem(n3, d3)}
{tabela_md(n3)}
{figura(f'{n3}_tempos.png', 'Tempo da consulta por cenário e estratégia com o posto D indisponível', nfig)}
<p><b>Análise.</b> {aprov} de {len(r3)} execuções foram aprovadas: em todos os cenários a
aplicação respondeu, devolveu os preços dos três postos disponíveis e marcou D como indisponível.
No cenário A a consulta leva cerca de {fmt(t('A_indisponivel_antes', 'concorrente'))} ms porque D
responde 503 rapidamente e o retry faz 3 tentativas com espera de 0,2 s e 0,4 s. No cenário B o
sequencial levou {fmt(t('B_morto_durante', 'sequencial'))} ms e o concorrente
{fmt(t('B_morto_durante', 'concorrente'))} ms: no sequencial a chamada a D só começa depois dos
três outros postos e, com o processo já encerrado, cada tentativa de conexão a uma porta fechada
demora cerca de 2 s no Windows (o sistema repete o SYN antes de recusar), somando ~6 s nas 3
tentativas. No cenário C o timeout corta a espera em ~5 s, nas duas estratégias.</p>
""")

    # Exp. 4
    d4, n4 = carregar("exp_4_circuit_breaker"); usados["4"] = n4
    lt = d4["linha_do_tempo"]
    fechado = [l["tempo_ms"] for l in lt if l["estado_circuito"] == "closed" and l["status_D"] != "sucesso"]
    aberto_pos = [l for l in lt if l["consulta"] > 3 and l["status_D"] != "sucesso"]
    trans = " → ".join([d4["transicoes_D"][0][0], *[p for _, p in d4["transicoes_D"]]]) if d4["transicoes_D"] else "—"
    rec = next((l for l in lt if l["status_D"] == "sucesso"), None)
    partes.append(f"""
<h2>7. Experimento 4 — Falhas recorrentes e Circuit Breaker</h2>
<p><b>Objetivo.</b> Mostrar a abertura do circuito após falhas consecutivas, o bloqueio das
chamadas seguintes e o retorno ao estado normal.</p>
<p><b>Procedimento.</b> D indisponível (simulação) e 8 consultas concorrentes seguidas. Depois D é
restaurado, aguarda-se o tempo do circuito (configurado em {fmt(d4['config']['cb_espera_s'], 0)} s
neste experimento, em vez de 10 s, para encurtar a execução) e consulta-se de novo. Limite de
abertura: {d4['config']['cb_limite_falhas']} consultas com falha seguidas (cada uma já com
{d4['config']['retry_tentativas']} tentativas de retry).</p>
{origem(n4, d4)}
{tabela_md(n4)}
{figura(f'{n4}_linha_do_tempo.png', 'Tempo de cada consulta; a cor indica o estado do circuito de D após a consulta', nfig)}
<p><b>Análise.</b> Veredito: <b>{d4['veredito']}</b>. As consultas 1 e 2 fazem as 3 tentativas a D e
custam em média {fmt(sum(fechado) / len(fechado) if fechado else None)} ms. Na 3ª falha seguida o
circuito passa a OPEN. A partir daí as consultas não chamam D (0 tentativas), respondem
"circuito aberto" e caem para cerca de
{fmt(sum(l['tempo_ms'] for l in aberto_pos) / len(aberto_pos) if aberto_pos else None)} ms: o
sistema deixa de gastar tempo e conexões com um serviço que sabidamente está falhando. Depois da
espera o circuito vai a HALF-OPEN e libera uma única chamada de teste; como D voltou, ela tem
sucesso e o circuito fecha. Sequência registrada: {trans}.
{f"A consulta {rec['consulta']} já trouxe o preço de D." if rec else ""}</p>
""")

    # Exp. 5
    d5, n5 = carregar("exp_5_simultaneas"); usados["5"] = n5
    r5 = d5["resultados"]
    cl = d5["clientes"]
    falhas = sum(r5[e][str(n)]["falhas"] for e in r5 for n in cl)
    vmax = {e: max(r5[e][str(n)]["vazao_rps"] for n in cl) for e in r5}
    lentas = [
        (e, n, sum(t > 5000 for t in r5[e][str(n)].get("tempos_ms", [])), len(r5[e][str(n)].get("tempos_ms", [])))
        for e in r5 for n in cl
    ]
    lentas = [x for x in lentas if x[2]]
    obs_lentas = (
        "<p><b>Valores atípicos.</b> Algumas consultas levaram mais de 5 s: "
        + "; ".join(f"{q} de {tot} no {e} com {n} clientes" for e, n, q, tot in lentas)
        + ". Nessas linhas a média e o p95 ficam inflados por poucas consultas lentas, enquanto a maioria "
        "ficou perto do tempo típico da estratégia. A causa não foi isolada; a hipótese mais provável é a "
        "disputa por conexões e CPU no início de cada rodada, com todos os processos na mesma máquina. "
        "Nenhuma dessas consultas falhou.</p>"
        if lentas else ""
    )
    partes.append(f"""
<h2>8. Experimento 5 — Múltiplas requisições simultâneas</h2>
<p><b>Objetivo.</b> Avaliar o comportamento com vários usuários ao mesmo tempo.</p>
<p><b>Procedimento.</b> {', '.join(str(c) for c in cl)} clientes em paralelo (threads), cada um com
{d5['consultas_por_cliente']} consultas, nas duas estratégias, com {d5['latencia_base_ms']} ms de
atraso em todos os postos. Mede-se o tempo médio e o p95 por consulta (visto pelo cliente), a vazão
(consultas concluídas por segundo) e as falhas.</p>
{origem(n5, d5)}
{tabela_md(n5)}
{figura(f'{n5}_clientes.png', 'Tempo médio, p95 e vazão em função do número de clientes simultâneos', nfig)}
<p><b>Análise.</b> Nenhuma das consultas falhou ({falhas} falhas no total). O concorrente atende
cada consulta em cerca de um atraso de posto (~{d5['latencia_base_ms']} ms mais o custo HTTP),
contra a soma dos quatro no sequencial, e por isso alcança vazão maior (até
{fmt(vmax['concorrente'], 1)} consultas/s, contra {fmt(vmax['sequencial'], 1)} no sequencial). Com
mais clientes o tempo de cada consulta cresce nas duas estratégias: o backend e os postos são
processos únicos, e as requisições passam a disputar CPU e a fila de eventos; a vazão deixa de
crescer na mesma proporção dos clientes, indicando o ponto de saturação desta máquina.</p>
{obs_lentas}
""")

    # Exp. 6
    d6, n6 = carregar("exp_6_recuperacao"); usados["6"] = n6
    fora = [l["tempo_ms"] for l in d6["linha_do_tempo"] if l["fase"] == "D fora"]
    partes.append(f"""
<h2>9. Experimento 6 — Recuperação do serviço</h2>
<p><b>Objetivo.</b> Mostrar que um serviço volta a ser usado sem reiniciar a aplicação.</p>
<p><b>Procedimento.</b> O processo de D é encerrado; 3 consultas (o circuito abre e as respostas são
parciais); D é iniciado de novo, na mesma porta, sem reiniciar o backend; consultas a cada 1 s até D
responder. O PID do backend é comparado antes e depois.</p>
{origem(n6, d6)}
{tabela_md(n6)}
{figura(f'{n6}_linha_do_tempo.png', 'Estado do circuito de D ao longo do tempo (verde: D respondeu; vermelho: indisponível)', nfig)}
<p><b>Análise.</b> Veredito: <b>{d6['veredito']}</b>. Com D fora, as consultas continuaram
respondendo com os 3 outros postos (média de {fmt(sum(fora) / len(fora))} ms, dominada pelas
tentativas de conexão à porta fechada) e o circuito abriu na 3ª. Depois que D foi reiniciado, ele
voltou a ser usado em {fmt(d6['tempo_recuperacao_s'], 2)} s, sem nenhuma intervenção no backend:
o circuito, já passado o tempo de espera, foi a HALF-OPEN, a chamada de teste teve sucesso e ele
fechou. O PID do backend foi o mesmo antes e depois
({'confirmado' if d6['pid_constante'] else 'NÃO confirmado'}): a recuperação foi só do serviço que
falhou. Na configuração padrão (espera de 10 s), a recuperação leva no máximo esse tempo após o
serviço voltar.</p>
""")
    def tm(cen, est):
        return next(r["tempo_ms"] for r in r3 if r["cenario"] == cen and r["estrategia"] == est)

    comp = [
        ("Funcionamento normal (Exp. 1)", seq["media"], con["media"], "completo"),
        (f"Latência de {niv[i_max]} ms em todos os postos (Exp. 2)", m["todos"]["sequencial"][i_max], m["todos"]["concorrente"][i_max], "completo"),
        (f"Latência de {niv[i_top]} ms em todos os postos (Exp. 2)", m["todos"]["sequencial"][i_top], m["todos"]["concorrente"][i_top], "parcial (timeouts)"),
        ("D indisponível, com retry (Exp. 3-A)", tm("A_indisponivel_antes", "sequencial"), tm("A_indisponivel_antes", "concorrente"), "parcial"),
        ("Processo de D encerrado durante a consulta (Exp. 3-B)", tm("B_morto_durante", "sequencial"), tm("B_morto_durante", "concorrente"), "parcial"),
        ("D pendurado, cortado pelo timeout (Exp. 3-C)", tm("C_pendurado", "sequencial"), tm("C_pendurado", "concorrente"), "parcial"),
        ("D com falha e circuito fechado (Exp. 4)", None, sum(fechado) / len(fechado) if fechado else None, "parcial"),
        ("D com circuito aberto (Exp. 4)", None, sum(l["tempo_ms"] for l in aberto_pos) / len(aberto_pos) if aberto_pos else None, "parcial"),
    ]
    trs = "".join(
        f"<tr><td>{html.escape(a)}</td><td>{fmt(b)}</td><td>{fmt(c_)}</td><td>{html.escape(d)}</td></tr>"
        for a, b, c_, d in comp
    )
    partes.append(f"""
<h2>10. Comparação dos tempos de resposta</h2>
<p>A tabela reúne o tempo médio da consulta (ms) nas principais situações medidas. "—" indica
situação medida só na estratégia concorrente.</p>
<table><thead><tr><th>Situação</th><th>Sequencial (ms)</th><th>Concorrente (ms)</th><th>Resultado</th></tr></thead>
<tbody>{trs}</tbody></table>
<p>Três padrões aparecem. (1) Sem latência as estratégias se equivalem; com latência o concorrente
ganha por um fator próximo ao número de serviços. (2) Toda falha custa tempo, mas o custo é limitado:
o timeout fixa o teto de cada chamada em 5 s e o retry acrescenta no máximo 0,6 s de espera. (3) O
Circuit Breaker é o único mecanismo que reduz o tempo de uma consulta com falha ao nível de uma
consulta normal, porque elimina a chamada ao serviço com problema.</p>
""")
    return "".join(partes), {"config": d1["config"], "usados": usados}


# ------------------------------------------------------------------ documento
CSS = """
@page { size: A4; margin: 2cm 2cm 2cm 2cm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 18pt; margin: 0 0 4pt; }
h2 { font-size: 13pt; margin: 18pt 0 6pt; border-bottom: 1px solid #ccc; padding-bottom: 2pt; break-after: avoid; }
p { text-align: justify; margin: 5pt 0; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0; font-size: 8.5pt; break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 3pt 5pt; text-align: right; }
th { background: #eef2f6; text-align: center; }
td:first-child { text-align: left; }
figure { margin: 8pt 0; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; max-height: 8.5cm; }
figcaption { font-size: 9pt; color: #444; margin-top: 2pt; }
.capa { text-align: center; margin-bottom: 14pt; }
.capa p { text-align: center; margin: 2pt 0; }
.nota { font-size: 9pt; color: #8a5a00; background: #fff6e0; padding: 3pt 6pt; border-left: 3px solid #e0a000; }
code { font-size: 9pt; background: #f2f2f2; padding: 0 2pt; }
ul { margin: 4pt 0 4pt 16pt; }
"""


def documento() -> str:
    corpo, meta = secoes()
    cfg = meta["config"]
    rapidos = [k for k, v in meta["usados"].items() if v.endswith("_rapido")]
    aviso = (
        f'<p class="nota">Os experimentos {", ".join(rapidos)} usam os dados do modo rápido. '
        "Os demais, a execução completa.</p>" if rapidos else ""
    )
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Relatório experimental — Agregador concorrente de preços de combustíveis</title>
<style>{CSS}</style></head><body>
<div class="capa">
<p>Universidade Federal do Sul e Sudeste do Pará — FACSI</p>
<p>Sistemas Distribuídos — Trabalho 2</p>
<h1>Relatório experimental</h1>
<p>Agregador concorrente de preços de combustíveis da Região Norte (dados ANP)</p>
<p>Professor: Gleison de Oliveira Medeiros</p>
<p>Grupo: Bruno, Gustavo, João Paulo, Ketly, Marília e Martiniano Gomes Barros Cirqueira Neto</p>
</div>
{aviso}
<h2>1. Objetivo</h2>
<p>Avaliar, com medições, o comportamento da aplicação Web distribuída: desempenho em funcionamento
normal, efeito da latência da rede, tolerância à indisponibilidade de serviços, funcionamento do
Circuit Breaker, comportamento sob requisições simultâneas e recuperação de serviços sem reinício da
aplicação. São os seis experimentos exigidos pelo enunciado.</p>

<h2>2. Ambiente e arquitetura avaliada</h2>
<p>O backend (FastAPI) recebe a consulta do frontend por REST/JSON e a repassa a quatro serviços
independentes, os postos A, B, C e D, também servidos por HTTP/REST, cada um com o seu recorte da
base de preços da ANP. Cada componente roda como um processo separado do sistema operacional, com
porta própria (backend 7100; postos 7101–7104). As consultas podem ser feitas em modo
<b>sequencial</b> (um posto após o outro) ou <b>concorrente</b> (os quatro ao mesmo tempo, com
<code>asyncio</code>). Os resultados válidos são consolidados e ordenados por preço; os postos que
falharem vão para a lista <code>indisponiveis</code> e a resposta sai parcial.</p>
<p><b>Mecanismos de tolerância a falhas (configuração usada):</b></p>
<ul>
<li>Timeout por chamada a um posto: {fmt(cfg['timeout_posto_s'], 0)} s. <i>Justificativa:</i> em
funcionamento normal um posto responde em dezenas de milissegundos (Exp. 1), então 5 s é uma folga de
mais de 100 vezes, que tolera picos de latência de alguns segundos (Exp. 2, até 4 s) sem descartar
respostas válidas. Ao mesmo tempo, mantém a espera do usuário num patamar aceitável para uma página
Web: na estratégia concorrente a consulta nunca passa de ~5 s, mesmo com serviços pendurados, como o
serviço de 8 s do exemplo do enunciado. Um posto mais lento que isso é tratado como falha.</li>
<li>Retry: até {cfg['retry_tentativas']} tentativas no total (nunca infinitas) para falhas transitórias:
conexão recusada ou interrompida, HTTP 5xx e serviço que se declara indisponível. A espera entre
tentativas é de {fmt(cfg['retry_espera_s'], 1)} s e dobra a cada nova tentativa (0,2 s e 0,4 s), dando
tempo a uma falha passageira de se resolver. Não se repete: timeout (repetir multiplicaria a espera de
5 s), erro do cliente (HTTP 4xx) e cidade/combustível não atendidos pelo posto, que não são falhas.</li>
<li>Circuit Breaker por posto: abre após {cfg['cb_limite_falhas']} consultas seguidas com falha, recusa
chamadas sem contatar o posto durante {fmt(cfg['cb_espera_s'], 0)} s (padrão) e então passa a HALF-OPEN,
liberando uma chamada de teste que o fecha (sucesso) ou o reabre (falha).</li>
<li>Registro estruturado de eventos (JSON Lines): cada tentativa, com posto, resultado e tempo;
mudanças de estado do circuito; chamadas bloqueadas; resumo de cada consulta.</li>
</ul>
<p><b>Máquina:</b> {html.escape(platform.system())} {html.escape(platform.release())},
Python {html.escape(platform.python_version())}, todos os processos na mesma máquina (rede local
<i>loopback</i>). Consulta padrão: Belém, gasolina comum.</p>

<h2>3. Metodologia</h2>
<p>Os experimentos são scripts (<code>experimentos/rest/</code>) que sobem os cinco processos, aplicam
as falhas e encerram tudo ao final. As falhas são injetadas de duas formas: por simulação em tempo de
execução (<code>PUT /api/simulacao</code>, que liga indisponibilidade ou atraso artificial nos postos
sem reiniciá-los) e por encerramento real do processo de um posto. O tempo total vem do campo
<code>tempo_ms</code> da resposta da API; o tempo individual de cada posto vem dos eventos
<code>tentativa</code> que o backend registra durante a consulta. Os dados brutos de cada
experimento, a configuração e trechos do registro de eventos estão em
<code>resultados/rest/exp_N_*.json</code>.</p>
{corpo}
<h2>11. Discussão: falhas e recuperação</h2>
<p>Os experimentos mostram três camadas complementares. O <b>timeout</b> limita quanto um serviço lento
pode atrasar a consulta (Exp. 2 e 3-C). O <b>retry</b> absorve falhas transitórias, ao custo de alguns
centésimos de segundo por tentativa (Exp. 3-A). O <b>Circuit Breaker</b> evita repetir esse custo
quando a falha é persistente: depois de aberto, a consulta volta a ser rápida e o serviço com problema
deixa de receber carga (Exp. 4). Em todos os casos a aplicação continuou respondendo, com resultado
parcial e indicação explícita do posto indisponível, e cada falha ficou registrada com tempo e motivo.
A recuperação é automática: quando o serviço volta, a chamada de teste do estado HALF-OPEN o
reincorpora sem reiniciar o backend (Exp. 6).</p>
<p><b>Limitações.</b> Todos os processos rodam na mesma máquina, então a latência de rede é simulada
por atraso artificial e não inclui perda de pacotes. No Windows, conectar a uma porta fechada leva
cerca de 2 s antes da recusa, o que torna mais lenta a consulta a um posto cujo processo foi
encerrado do que a um posto que responde "indisponível". Os exps. 4 e 6 usam espera de 3 s no
circuito, em vez dos 10 s padrão, apenas para encurtar a execução.</p>

<h2>12. Conclusões sobre tolerância a falhas</h2>
<p>A estratégia concorrente reduz o tempo da consulta para perto do tempo do posto mais lento e
aumenta a vazão sob carga. Os mecanismos de tolerância a falhas cumprem o papel esperado: a falha de
um serviço não derruba a aplicação, o Circuit Breaker abre na 3ª falha consecutiva e protege o tempo
de resposta, e o serviço é reincorporado automaticamente quando volta, sem reiniciar o sistema.</p>
</body></html>"""


def main() -> None:
    SAIDA_HTML.parent.mkdir(parents=True, exist_ok=True)
    SAIDA_HTML.write_text(documento(), encoding="utf-8")
    print(f"→ HTML: {SAIDA_HTML.relative_to(RAIZ)}")
    nav = next((n for n in NAVEGADORES if Path(n).exists() or shutil.which(n)), None)
    if nav is None:
        sys.exit("Chrome/Edge não encontrado: abra o HTML e imprima em PDF.")
    subprocess.run(
        [nav, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
         f"--print-to-pdf={SAIDA_PDF}", SAIDA_HTML.as_uri()],
        check=True, capture_output=True, timeout=120,
    )
    print(f"→ PDF: {SAIDA_PDF.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
