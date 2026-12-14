"""Gera a documentação e os slides em HTML autocontido."""
from html import escape
from pathlib import Path
import re
import json
from statistics import mean

DOC = Path("docs")
RESULT = Path("resultados/trabalho2")
CARGA = Path("resultados/carga")


def ler(nome):
    return (DOC/nome).read_text(encoding="utf8")


def svg(nome):
    return ler(nome+".svg").replace("tip", nome+"-tip")


def texto(s):
    return re.sub(r"\x60([^\x60]+)\x60",r"<code>\1</code>",escape(s))


def markdown(source):
    linhas = source.strip().splitlines()
    out = []
    while linhas:
        l = linhas.pop(0)
        if l.startswith("~~~"):
            bloco = []
            while not linhas[0].startswith("~~~"):
                bloco.append(linhas.pop(0))
            linhas.pop(0)
            out.append("<pre>"+escape("\n".join(bloco))+"</pre>")
        elif l.startswith("!["):
            out.append(svg(l.split("(")[1].split(".")[0]))
        elif l.startswith("### "):
            out.append("<h3>"+texto(l[4:])+"</h3>")
        elif l.startswith("|"):
            tabela = [l]
            while linhas and linhas[0].startswith("|"):
                tabela.append(linhas.pop(0))
            out.append("<table>")
            for i,linha in enumerate(tabela):
                if i == 1:
                    continue
                tag = "td" if i else "th"
                out.append("<tr>"+"".join(f"<{tag}>{texto(c.strip())}</{tag}>" for c in linha.strip("|").split("|"))+"</tr>")
            out.append("</table>")
        elif l:
            out.append("<p>"+texto(l)+"</p>")
    return "".join(out)


inicio = """<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Abastece Norte · Trabalho 2</title><style>
*{box-sizing:border-box}body{margin:0;font-family:"Segoe UI",Arial,sans-serif;background:#e5efef;color:#123947}
section{background:white}header,footer{display:flex;align-items:center;justify-content:space-between;color:#006b60;font-weight:650}
h1,h2,h3,p,figure{margin:0}svg{display:block;width:100%}h2,h3{color:#007267}
code,pre{font: .92em Consolas,monospace}pre,aside{background:#e6f5ef;border-left:4px solid #008570;padding:14px}
pre{white-space:pre-wrap;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%}td,th{text-align:left;vertical-align:top}
td{border-bottom:1px solid #c9d8da}th{background:#153d4a;color:white}tr:nth-child(odd){background:#f3f8f7}
@media print{body{print-color-adjust:exact;background:white}section{break-after:page}section:last-of-type{break-after:auto}}
"""


def documento():
    css = """body{font-size:15px;line-height:1.47}section{max-width:780px;margin:20px auto;padding:32px}
    header{font-size:12px;letter-spacing:.7px;padding-bottom:10px;border-bottom:2px solid #057c6c}
    h1{font-size:29px;margin:18px 0;line-height:1.2}h3,p,svg,table{margin:12px 0}h3{font-size:16px}
    td,th{font-size:13.5px;padding:6px;line-height:1.32;overflow-wrap:anywhere}td:first-child{font-weight:650}
    table{table-layout:fixed}td:first-child,th:first-child{width:19%}
    section:nth-child(6) td:nth-child(2),section:nth-child(6) th:nth-child(2){width:34%;font-size:13px}
    .rf td:first-child,.rf th:first-child{width:10%}
    @page{size:A4;margin:14mm}@media print{section{margin:0;padding:0}body{font-size:14.5px}}
    </style><body>"""
    contrato = ler("contrato-rest.md").replace(chr(96)*3,"~~~")
    partes = [s.split("\n",1) for s in contrato.split("\n## ")[1:]]
    requisitos = ler("requisitos.md").split("\n## ")
    rf = requisitos[1].splitlines()[2:]
    partes.extend([("Requisitos funcionais · 1 de 2","\n".join(rf[:10])),
                   ("Requisitos funcionais · 2 de 2","\n".join(rf[:2]+rf[10:])),
                   ("Requisitos não funcionais",requisitos[2].split("\n",1)[1])])
    partes.insert(0, ("Abastece Norte · Documento técnico", """UNIFESSPA · Faculdade de Sistemas de Informação
Curso de Sistemas de Informação · Sistemas Distribuídos · Trabalho 2
Professor Gleison de Oliveira Medeiros
Grupo III · Bruno, Gustavo, João Paulo, Ketly, Marília e Martiniano Gomes Barros Cirqueira Neto
### Objetivo
Comparar preços por cidade e combustível sem perder as ofertas válidas quando um dos quatro serviços falhar. A compra antecipada simula a disputa por lotes finitos. O projeto não processa pagamentos.
### Executar o laboratório
1. Na raiz de agregador-concorrente-api, com Python 3.10 ou superior, execute ~python -m scripts.web_local~. Aguarde o início dos cinco processos. O laboratório não requer pacotes externos.
2. Na pasta agregador-concorrente-frontend, use Node.js 24 e execute ~npm ci~ e ~npm run dev~. Abra o endereço indicado pelo Vite. Selecione Belém, gasolina comum e estratégia concorrente.
3. No Simulador, desligue D, aplique e consulte. Consulte outra vez dentro de 5 s. Reative D e consulte após a pausa. Confira a recuperação em ~logs/consultas.jsonl~. Encerre cada terminal com Ctrl+C.
### Reprodução e limites
Na raiz da API, ~python -m experimentos.trabalho2~ cria um laboratório separado nas portas 8200 e 6201 a 6204. O relatório e os dados ficam em ~resultados/trabalho2~. O roteiro de apresentação está em ~docs/roteiro.md~.
Depois, ~python -m experimentos.carga_http~ usa as mesmas portas para testar até 100 clientes, atrasos de rede e reservas simultâneas. Veja ~resultados/carga~. Na tela Simulador, o navegador pode enfileirar conexões. O roteiro Python sincroniza clientes independentes antes do envio.
O relatório mede comunicação HTTP local e usa dados fictícios. O modo opcional FastAPI depende de ~python -m pip install -r requirements.txt~ e ~python -m scripts.demo_api --servir~. Não execute as duas opções nas mesmas portas. Os testes entregues não validam essa variante.""".replace("~",chr(96))))
    paginas = []
    for i,(titulo,corpo) in enumerate(partes,1):
        classe = "rf" if "Requisitos" in titulo else ""
        paginas.append(f'<section class="{classe}"><header>ABASTECE NORTE · SISTEMAS DISTRIBUÍDOS <span>GRUPO III &nbsp; / &nbsp; {i:02}</span></header><h1>{titulo}</h1>{markdown(corpo)}</section>')
    (DOC/"documentacao.html").write_text(inicio+css+"".join(paginas)+"</body></html>",encoding="utf8")

def slides():
    dados = json.loads((RESULT/"medicoes.json").read_text(encoding="utf8"))
    carga = json.loads((CARGA/"resumo.json").read_text(encoding="utf8"))["grupos"]
    rede = next(g for g in carga if g["rede_ms"] == 800)
    pico = next(g for g in carga if g["usuarios"] == 100)
    original = [r for r in dados["consultas"] if r["exp"] == 5 and r["fase"] == "12"]
    retries = sum(t["evento"] == "retry" for r in original for p in r["postos"].values()
                  for t in p["tentativas"])
    def tempo(n, fase):
        return f'{mean(r["total"] for r in dados["consultas"] if r["exp"]==n and r["fase"]==fase):.2f}'.replace(".",",")
    def chart(n, pasta=RESULT):
        return (pasta/f"grafico-{n}.svg").read_text(encoding="utf8")
    def passos(*itens):
        return '<div class="cards">'+''.join(f'<article><b>{i:02}</b><h3>{a}</h3><p>{b}</p></article>' for i,(a,b) in enumerate(itens,1))+'</div>'
    def dupla(fig, nota):
        return f'<div class="dupla"><figure>{fig}</figure><aside>{nota}</aside></div>'
    paginas = [
        ("Bruno","Abastece Norte",'<div class="hero">Como comparar preços quando um dos quatro postos deixa de responder?</div><p>UNIFESSPA · FACSI · Sistemas Distribuídos<br>Professor Gleison de Oliveira Medeiros</p>',"Trabalho 2 · Grupo III · Aplicação Web distribuída"),
        ("Bruno","Da pesquisa à reserva",svg("casos-web"),"Ao vivo · Abra Ofertas e consulte gasolina comum em Belém. Mostre as quatro respostas."),
        ("Gustavo","Uma consulta, quatro serviços",svg("arquitetura-web"),"Ao vivo · Mostre o POST do navegador e as quatro consultas no terminal do agregador."),
        ("Gustavo","O que o navegador recebe?",dupla('<pre>POST /api/consultas/combinar\n\n{\n  "cidade": "Belém",\n  "combustivel": "gasolina_comum",\n  "estrategia": "concorrente"\n}</pre>',"O JSON traz o ranking, os postos sem oferta e o tempo medido. HTTP 200 pode acompanhar uma resposta parcial."),"Ao vivo · Abra Rede no navegador e compare os campos enviados e recebidos."),
        ("João Paulo","Esperar em série ou em paralelo?",dupla(chart(1),f"Três consultas por modo. A média caiu de {tempo(1,'sequencial')} para {tempo(1,'concorrente')} ms, com todas as ofertas."),"Experimento 1 · Abra Simulador e compare as duas estratégias."),
        ("João Paulo","Quando o atraso de D passa a pesar",dupla(chart(2),"B demora cerca de 320 ms. Abaixo desse valor, acelerar D tem pouco efeito. Acima dele, D tende a determinar o tempo total."),"Experimento 2 · Ajuste D para 850 ms, aplique, consulte e restaure 390 ms."),
        ("João Paulo","Dez usuários em uma rede lenta",dupla(chart(3,CARGA),
            f'Com 800 ms de ida e volta, o tempo médio foi {round(rede["media_ms"])} ms. O limite dos postos começa quando o agregador recebe a consulta.'),
            "Simulador · Compare 10 usuários com 0 e 800 ms de atraso de rede."),
        ("Ketly","Três ofertas continuam disponíveis",passos(("Interromper D","Desligue D manualmente, aplique e consulte. Observe as duas tentativas."),("Conferir a resposta","A, B e C continuam no ranking. D aparece entre os indisponíveis."),("Interpretar o preço","O menor preço considera somente os postos que responderam.")),"Experimento 3 · Mostre a resposta parcial. Mantenha D desligado para o próximo teste."),
        ("Ketly","Quando D excede o limite",svg("sequencia-web"),"Leitura · Até 1 s por tentativa e uma espera de 100 ms antes da repetição."),
        ("Marília","Como o circuito protege a consulta",svg("circuito-web"),"Experimento 4 · Consulte com D desligado. Repita em menos de 5 s para mostrar o bloqueio."),
        ("Marília","O serviço voltou. E o circuito?",dupla(chart(3),"Reative D e aplique 390 ms. Aguarde a pausa e consulte. A sondagem bem-sucedida fecha o circuito e devolve a quarta oferta."),"Ao vivo · Confira no registro a transição de HALF-OPEN para CLOSED."),
        ("Martiniano","Três compradores disputam 32 L",passos(("Primeiro pedido","16 L por R$ 89,44. A economia é de R$ 4,80 e restam 16 L."),("Segundo pedido","Últimos 16 L por R$ 5,59/L. O preço volta a R$ 5,89/L."),("Terceiro pedido","Sem débito. O lote está concluído. O cliente pode escolher o Tapajós.")),"Ao vivo · Use Disputar com 3 pedidos no Horizonte em Belém e confira o histórico."),
        ("Martiniano","Mais clientes, mais espera",dupla(chart(4),
            f'Com 12 clientes simultâneos, {sum(r["ofertas"]==4 for r in original)} de {len(original)} consultas retornaram quatro ofertas. O agregador realizou {retries} novas tentativas.'),
            "Experimento 5 · Três rodadas por nível no laboratório original."),
        ("Martiniano","O que muda com 100 clientes?",dupla(chart(2,CARGA),
            f'{pico["completas"]} de {pico["consultas"]} consultas foram completas e {pico["parciais"]} foram parciais. O P95 chegou a {round(pico["p95_ms"])} ms.'),
            "Teste ampliado · Fila de 128 conexões e até 80 chamadas aos postos em paralelo. A carga é de curta duração."),
        ("Martiniano","Só o processo de D mudou",passos(("Antes",f'Agregador PID {dados["pids"]["api"]}. Posto D PID {dados["pids"]["D"]}.'),("Interrupção",f'Três ofertas em {tempo(6,"processo parado")} ms. Os outros processos continuaram ativos.'),("Recuperação",f'D voltou com PID {dados["pids_finais"]["D"]}. Quatro ofertas em {tempo(6,"sondagem")} ms.')),"Experimento 6 · A recuperação da consulta não restaura pedidos mantidos apenas em memória."),
        ("Grupo III","O que aprendemos",passos(("Concorrência","Sobrepor as esperas reduziu o tempo da consulta normal."),("Disponibilidade","Uma resposta parcial mantém a comparação útil, com cobertura menor."),("Recuperação","O retry trata falhas breves. O circuito evita insistir em um serviço sem resposta.")),"107 consultas em ambiente HTTP local · Dados fictícios e atrasos controlados.")
    ]
    css = """body{background:#102f39;display:grid;place-items:center;min-height:100vh}
    section{display:none;width:min(100vw,177.77vh);aspect-ratio:16/9;container-type:inline-size;background:#f8fbfa}
    section.ativo{display:block}main{padding:3.2cqw 5cqw;display:grid;height:100%;grid-template-rows:3cqw 6cqw 1fr 5.5cqw}
    header,footer{font-size:1.4cqw}header{border-bottom:.16cqw solid #248c79;padding-bottom:1cqw}
    footer{border-top:.12cqw solid #aad4ca;font-size:1.55cqw;line-height:1.3;padding-top:.8cqw}
    h1{font-size:3.45cqw;letter-spacing:-.12cqw;align-self:end;line-height:1.12}
    .content{display:grid;align-content:center;justify-items:center;font-size:2cqw;line-height:1.4}
    .content>svg{width:auto;height:32cqw;max-width:88cqw}
    .dupla,.cards{display:grid;grid-template-columns:60% 37%;gap:3%;width:100%;align-items:center}
    .dupla aside{font-size:2cqw;padding:2cqw;border-width:.45cqw}
    .dupla svg{font-weight:500}pre{font-size:1.85cqw;line-height:1.5;padding:2.3cqw}
    .cards{grid-template-columns:repeat(3,1fr);gap:2%;align-items:stretch}article{padding:2.2cqw;background:#e4f2ef;border-radius:1.4cqw}
    article b{font-size:3.2cqw;color:#087765}h3{margin:1cqw 0;color:#143947;font-size:2.1cqw}article p{font-size:1.8cqw}
    section:first-of-type{background:#10393d;color:white}section:first-of-type header,section:first-of-type footer{color:#9bead2}
    .hero{font-size:4.25cqw;line-height:1.16;font-weight:650;margin-bottom:3cqw;color:#a0efd7}
    section:first-of-type .content{justify-items:start}nav{position:fixed;bottom:.5vh;right:1vw}button{background:#075d59;color:white;border:0;border-radius:9px;padding:.4em 1em;cursor:pointer}
    @page{size: 1280px 720px;margin:0}@media print{body{display:block}section{display:block!important;width:1280px;height:720px}nav{display:none}}
    </style><body>"""
    html = inicio+css
    for i,(nome,titulo,conteudo,nota) in enumerate(paginas,1):
        html += f'<section><main><header>ABASTECE NORTE &nbsp; / &nbsp; {nome.upper()}<span>{i:02} &nbsp; / &nbsp; {len(paginas)}</span></header><h1>{titulo}</h1><div class="content">{conteudo}</div><footer>{nota}</footer></main></section>'
    html += """<nav><button aria-label="Anterior" onclick="ir(-1)">←</button> <button aria-label="Próximo" onclick="ir(1)">→</button></nav>
    <script>
    const slides=[...document.querySelectorAll('section')];let i=Number(location.hash.slice(1))||1;
    function ir(n){i=Math.max(1,Math.min(slides.length,i+n));slides.forEach((s,j)=>s.classList.toggle('ativo',j===i-1));location.hash=i}
    ir(0);onkeydown=e=>{if(['ArrowRight','PageDown',' '].includes(e.key))ir(1);if(['ArrowLeft','PageUp'].includes(e.key))ir(-1)}
    </script></body></html>"""
    (DOC/"apresentacao.html").write_text(html,encoding="utf8")


if __name__ == "__main__":
    documento()
    slides()
