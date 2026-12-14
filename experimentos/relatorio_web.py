"""Gera o relatório de laboratório a partir das medições HTTP."""
import json
from datetime import datetime
from statistics import mean, median
from math import ceil
from html import escape
from pathlib import Path

PASTA = Path("resultados/trabalho2")


def fmt(v):
    return f"{v:.2f}".replace(".", ",") if isinstance(v, float) else escape(str(v))


def tabela(cab, linhas):
    def linha(valores, tag):
        return "<tr>"+"".join(f"<{tag}>{fmt(v)}</{tag}>" for v in valores)+"</tr>"
    return ("<div class=wrap><table><thead>"+linha(cab.split("|"), "th")+
            "</thead><tbody>"+"".join(linha(l,"td") for l in linhas)+"</tbody></table></div>")


def grafico(n, titulo, pares, pasta=PASTA):
    largura = 680
    maior = max(v for _,v in pares) or 1
    svg = [f'<svg viewBox="0 0 {largura} {len(pares)*33+42}" xmlns="http://www.w3.org/2000/svg" role="img">',
           f'<title>{escape(titulo)}</title><g font-family="Segoe UI, sans-serif" fill="#153a40" font-size="14">',
           f'<text x="4" y="17" font-weight="700">{escape(titulo)}</text>']
    for i,(k,v) in enumerate(pares):
        y = i*33+34
        cor = "#087c71" if i%2 else "#23495d"
        svg.append(f'<text x="0" y="{y+15}">{escape(k)}</text>'
                   f'<rect x="146" y="{y}" height="19" width="{420*v/maior:.2f}" rx="4" fill="{cor}"/>'
                   f'<text x="662" text-anchor="end" y="{y+15}">{fmt(v)}</text>')
    figura = "".join(svg)+"</g></svg>"
    (pasta/f"grafico-{n}.svg").write_text(figura, encoding="utf8")
    return "<figure>"+figura+"</figure>"


def pagina(n, titulo, corpo, total=4):
    return f"""<section><header>UNIFESSPA · FACSI &nbsp; / &nbsp; SISTEMAS DISTRIBUÍDOS <b>GRUPO III &nbsp; · &nbsp; {n:02} / {total:02}</b></header>
    <h1>{titulo}</h1>{corpo}</section>"""


ESTILO = """<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Abastece Norte · Experimentos HTTP</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#eaf1f3;font:15px/1.48 "Segoe UI",sans-serif;color:#193846}
section{max-width:820px;background:white;padding:38px;margin:24px auto}
header{display:flex;justify-content:space-between;font-weight:600;font-size:12px;border-bottom:2px solid #098273;padding-bottom:13px;color:#007066}
h1{font-size:30px;line-height:1.2;letter-spacing:-1px;margin:20px 0 12px}
h2{font-size:19px;color:#006b62;margin:19px 0 9px}p{margin:10px 0}
aside,figure{margin:14px 0;padding:14px 18px;border-radius:12px;background:#ecf7f4}
aside{border-left:4px solid #008779}svg{width:100%;display:block}
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
td,th{padding:7px 8px;border-bottom:1px solid #dae5e5;text-align:right}
td:first-child,th:first-child{text-align:left}th{background:#193c4b;color:white;font-weight:600}
.wrap{overflow:auto}small{color:#48636c;font-size:13px}
@page{size:A4;margin:14mm}
@media print{body{background:white;font-size:14px;line-height:1.32}figure{padding:6px 14px;margin:9px 0}svg{max-width:555px;margin:auto}
h1{margin:12px 0 8px;font-size:27px}h2{margin:13px 0 6px}p{margin:7px 0}aside{margin:10px 0;padding:10px 14px}
td,th{padding:5px 6px}table{font-size:13px}body{print-color-adjust:exact}section{margin:0;padding:0;break-after:page}section:last-child{break-after:auto}.wrap{overflow:visible}}
</style><body>"""

def gerar():
    dados = json.loads((PASTA/"medicoes.json").read_text(encoding="utf8"))

    def grupo(exp, fase=None):
        return [r for r in dados["consultas"] if r["exp"] == exp and
                (fase is None or r["fase"] == str(fase))]

    def media(rs, campo="total"):
        return mean(r[campo] for r in rs)

    def individual(rs, n):
        return mean(r["postos"][n]["tempo_ms"] for r in rs)

    def falhas(rs):
        linhas = []
        for r in rs:
            d = r["postos"]["D"]
            linhas.append([r["fase"].capitalize(),r["http"],r["ofertas"],r["total"],
                           d["status"], len(d["tentativas"]),d["circuito"]])
        return tabela("Etapa|HTTP|Ofertas|Total (ms)|D|Chamadas D|Estado final", linhas)

    modos = ["sequencial","concorrente"]
    seq, conc = [media(grupo(1,m)) for m in modos]
    html = ESTILO + pagina(1,"Abastece Norte · Consultas HTTP",f"""
    <small>Trabalho 2 · Experimentos 1 e 2 · {dados["inicio"][:10]} · Belém, gasolina comum</small>
    <aside><strong>{fmt(100*(1-conc/seq))}% menos tempo médio</strong> ao consultar os quatro postos em paralelo.
    A média do cliente passou de {fmt(seq)} para {fmt(conc)} ms.</aside>
    <h2>01 &nbsp; Funcionamento normal</h2>
    <p>Três consultas por estratégia, alternadas após um aquecimento. A tabela mostra médias em ms. O cliente mede do envio até a leitura do JSON. O agregador mede a consulta aos postos.</p>
    {tabela("Modo|Cliente|Agregador|A|B|C|D|Ofertas¹", [[m.capitalize(),media(rs),media(rs,"backend"),*[individual(rs,n) for n in "ABCD"],sum(r["ofertas"] for r in rs)] for m in modos for rs in [grupo(1,m)]])}
    <small>¹ Soma das três consultas de cada modo. Cada consulta retornou quatro ofertas.</small>
    {grafico(1,"Tempo médio no cliente (ms)",[(m.capitalize(),media(grupo(1,m))) for m in modos])}
    <h2>02 &nbsp; Impacto da latência</h2>
    <p>Variamos o atraso de D na estratégia concorrente. A, B e C permaneceram em 180, 320 e 240 ms. Cada linha reúne três consultas.</p>
    {tabela("Atraso em D|D médio (ms)|Cliente (ms)|Máximo (ms)|Ofertas",[[str(a)+" ms",individual(rs,"D"),media(rs),max(r["total"] for r in rs),sum(r["ofertas"] for r in rs)] for a in [0,200,390,600,850] for rs in [grupo(2,a)]])}
    {grafico(2,"Tempo médio do cliente por atraso aplicado a D (ms)",[(f"D · {a} ms",media(grupo(2,a))) for a in [0,200,390,600,850]])}
    <p>Com D abaixo de 320 ms, B ainda limita o tempo da consulta. Quando D passa a ser o mais lento, a duração total acompanha seu atraso. Os valores incluem o custo de comunicação e escalonamento.</p>""")

    r = grupo(3)[0]
    d = r["postos"]["D"]
    delta = (datetime.fromisoformat(dados["desligamento"])-datetime.fromisoformat(d["tentativas"][0]["inicio_utc"])).total_seconds()*1000
    etapas = grupo(4)
    html += pagina(2,"Falhas e respostas parciais",f"""
    <h2>03 &nbsp; Desligamento durante a consulta</h2>
    <p>Com D configurado para 700 ms, o controle confirmou a indisponibilidade {fmt(delta)} ms após o início da primeira tentativa. O agregador recebeu respostas válidas de A, B e C e informou a falha de D na mesma resposta JSON.</p>
    {falhas(grupo(3))}
    <p>Tempos individuais na consulta interrompida, em ms. D inclui a segunda tentativa e a espera entre chamadas.</p>
    {tabela("Posto|A|B|C|D",[["Duração",*[r["postos"][n]["tempo_ms"] for n in "ABCD"]]])}
    <aside>O HTTP 200 indica que o agregador respondeu. A cobertura da consulta depende da quantidade de ofertas e da lista de postos indisponíveis.</aside>
    <h2>04 &nbsp; Falhas recorrentes e Circuit Breaker</h2>
    <p>Aplicamos 1.500 ms a D com limite de 1.000 ms por tentativa. Duas expirações separadas por 100 ms abriram o circuito. Durante os 5 s seguintes, as consultas ignoraram D.</p>
    {falhas(etapas)}
    {grafico(3,"Tempo no cliente durante a sequência de falhas (ms)",[(r["fase"].capitalize(),r["total"]) for r in etapas])}
    <p>Após a primeira pausa, a sondagem em HALF-OPEN encontrou D ainda lento e reabriu o circuito. Restauramos D para 390 ms. Após a segunda pausa, a nova sondagem teve sucesso e o circuito voltou a CLOSED.</p>
    <aside>A primeira chamada bloqueada economizou {fmt(etapas[0]["total"]-etapas[1]["total"])} ms frente ao timeout com retry. A resposta continuou parcial, com três ofertas. O bloqueio reduz a espera, sem restaurar o serviço.</aside>""")

    lotes = []
    for n in (1,4,8,12):
        rs = grupo(5,n)
        tempos = sorted(r["total"] for r in rs)
        duracoes = []
        for i in range(1,4):
            lote = [r for r in rs if r["rodada"] == i]
            duracoes.append((max(datetime.fromisoformat(r["fim"]) for r in lote)-
                             min(datetime.fromisoformat(r["inicio"]) for r in lote)).total_seconds())
        repeticoes = sum(t["evento"]=="retry" for r in rs for p in r["postos"].values() for t in p["tentativas"])
        lotes.append([n,len(rs),sum(r["ofertas"]==4 for r in rs),media(rs),median(tempos),
                      tempos[ceil(.95*len(rs))-1],max(tempos),repeticoes,len(rs)/sum(duracoes)])
    html += pagina(3,"Capacidade sob carga",f"""
    <h2>05 &nbsp; Múltiplas requisições simultâneas</h2>
    <p>Clientes Python em threads separadas aguardaram uma barreira antes de abrir conexões HTTP independentes. Cada cliente solicitou uma consulta concorrente aos quatro postos. Executamos três lotes por nível, sem pausa entre clientes de um mesmo lote.</p>
    {tabela("Clientes|Consultas|Completas|Média|Mediana|P95|Máximo|Retries|Req/s",lotes)}
    <small>Tempos em ms no cliente. P95 usa o valor na posição arredondada para cima de 95% da amostra ordenada. A taxa é o total de consultas dividido pela soma das durações dos lotes.</small>
    {grafico(4,"Tempo médio por consulta (ms)",[(str(l[0])+" cliente(s)",l[3]) for l in lotes])}
    {grafico(5,"Consultas atendidas por segundo nos lotes",[(str(l[0])+" cliente(s)",l[-1]) for l in lotes])}
    <aside><strong>{sum(l[2] for l in lotes)} de {sum(l[1] for l in lotes)} consultas completas.</strong> Com 12 clientes, a média foi {fmt(lotes[-1][3]/lotes[0][3])} vezes a média de um cliente. Foram necessárias {lotes[-1][7]} novas chamadas aos postos nesse nível.</aside>
    <p>Uma resposta completa pode ocultar uma primeira tentativa expirada. Cada lote de 12 consultas dispara até 48 chamadas iniciais aos postos. O tempo de fila e a disputa por recursos locais podem afetar o resultado, mas o teste não isola suas contribuições.</p>
    <p>Os lotes medem rajadas curtas. O maior nível testado não determina a capacidade máxima sustentada. Com poucas amostras, o P95 também é sensível a valores extremos.</p>""")

    html += pagina(4,"Recuperação e conclusões",f"""
    <h2>06 &nbsp; Interrupção real de um processo</h2>
    <p>Encerramos o processo de D e fizemos uma consulta antes de iniciar uma nova instância na mesma porta. Após a pausa do circuito, consultamos duas vezes para distinguir a sondagem do atendimento normal.</p>
    {falhas(grupo(6))}
    {tabela("Processo|Agregador|A|B|C|D",[[nome,*[dados[chave][n] for n in ("api","A","B","C","D")]] for nome,chave in [("PID inicial","pids"),("PID final","pids_finais")]])}
    <p>O PID mudou apenas em D. O agregador e os três outros postos permaneceram ativos. A recuperação das consultas não implica recuperação de reservas em memória, que se perdem ao reiniciar o posto.</p>
    <h2>O que os experimentos demonstram</h2>
    <aside><strong>Disponibilidade e completude são medidas distintas.</strong> O agregador continuou respondendo durante a perda de um posto. Nesse intervalo, o menor preço representa apenas os fornecedores que responderam.</aside>
    <p><b>Tempo de resposta.</b> O modo concorrente sobrepõe as esperas. Um posto lento ainda pode atrasar o conjunto até o timeout. O retry permite recuperar falhas transitórias e aumenta o custo quando a falha persiste.</p>
    <p><b>Recuperação.</b> O circuito limita esse custo nas consultas seguintes. Uma pausa curta demais gera sondagens inúteis. Uma pausa longa demais deixa ofertas de fora mesmo após o retorno do posto. Os 5 s usados aqui são um parâmetro de demonstração.</p>
    <h2>Escopo e reprodução</h2>
    <p>Execução local em {dados["inicio"][:10]}, de {dados["inicio"][11:19]} a {dados["fim"][11:19]} UTC. Foram registradas {len(dados["consultas"])} consultas, excluído o aquecimento. O laboratório usa REST/JSON, o servidor Python de scripts.web_local, quatro CSVs fictícios e cinco processos na mesma máquina. Os atrasos são artificiais. Não foi medida a renderização no navegador nem a latência da internet.</p>
    <p>Na raiz da API, execute <code>python -m experimentos.trabalho2</code>. Consulte os arquivos de medições, registros e gráficos em <code>resultados/trabalho2</code>.</p>""")
    (PASTA/"relatorio.html").write_text(html+"</body></html>", encoding="utf8")


if __name__ == "__main__":
    gerar()
