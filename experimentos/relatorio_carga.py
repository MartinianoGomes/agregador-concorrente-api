"""Gera o suplemento experimental sem alterar as medições originais."""
import csv
import json
from collections import Counter
from pathlib import Path

from experimentos.relatorio_web import ESTILO, fmt, grafico, pagina, tabela


def gerar(pasta=Path("resultados/carga")):
    dados = json.loads((pasta/"resumo.json").read_text(encoding="utf8"))
    with (pasta/"reservas.csv").open(encoding="utf-8-sig", newline="") as f:
        pedidos = list(csv.DictReader(f, delimiter=";"))
    grupos = dados["grupos"]

    def fase(nome):
        return next(g for g in grupos if g["cenario"] == nome)

    def figura(numero, titulo, pares):
        return grafico(numero, titulo, pares, pasta)

    normais = [g for g in grupos if g["cenario"] == "normal"]
    base = next(g for g in normais if g["usuarios"] == 10)
    nivel = normais[-1]
    with (pasta/"consultas.csv").open(encoding="utf-8-sig", newline="") as f:
        completas = Counter(
            r["rodada"] for r in csv.DictReader(f, delimiter=";")
            if r["cenario"] == "normal" and int(r["usuarios"]) == nivel["usuarios"]
            and r["http"] == "200" and r["ofertas"] == "4"
        )
    por_rodada = " / ".join(str(completas[str(i)]) for i in range(1, nivel["rodadas"]+1))
    referencia = normais[-2]
    total = sum(g["consultas"] for g in grupos)
    html = ESTILO + pagina(1, "Abastece Norte · Testes de carga", f"""
    <small>Trabalho 2 · {dados["inicio_utc"][:10]} · {fmt(dados["sistema"])} · Python {fmt(dados["python"])} · Servidor HTTP da biblioteca padrão</small>
    <aside><strong>{total} consultas HTTP</strong> em Belém para gasolina comum, incluindo os cenários de rede e falha.
    O cliente abriu uma conexão por usuário. O agregador consultou quatro postos em paralelo em processos independentes.</aside>
    <h2>01 &nbsp; Aumento do número de usuários</h2>
    <p>Três rodadas por nível. As threads aguardaram uma barreira antes do envio.
    Os atrasos em A, B, C e D foram 180, 320, 240 e 390 ms. O tempo de cada consulta inclui o recebimento do JSON.</p>
    {tabela("Usuários|Consultas|Completas|Parciais|Vazias|Erros|Média|P95|Resp/s",
            [[g[k] for k in ("usuarios","consultas","completas","parciais","vazias","erros",
                             "media_ms","p95_ms","respostas_s")] for g in normais])}
    <small>Tempos em ms. P95 é o tempo até o qual terminaram pelo menos 95% das consultas.
    A taxa divide as respostas HTTP 200 pela soma das durações das rodadas. Inclui respostas parciais ou vazias.</small>
    {figura(1,"Tempo médio por consulta (ms)",[(str(g["usuarios"])+" cliente(s)", g["media_ms"]) for g in normais])}
    {figura(2,"P95 do tempo de consulta (ms)",[(str(g["usuarios"])+" cliente(s)",g["p95_ms"]) for g in normais])}
    <p>Com {referencia["usuarios"]} usuários, {referencia["completas"]} de {referencia["consultas"]} consultas foram completas.
    Com {nivel["usuarios"]}, a cobertura completa foi de {fmt(100*nivel["completas"]/nivel["consultas"])}%.
    <strong>Consultas completas por rodada de {nivel["usuarios"]} usuários · {por_rodada}.</strong>
    Nesse nível, {nivel["timeouts"]} tentativas expiraram e houve {nivel["retries"]} repetições.</p>
    <p>A fila do servidor comporta 128 conexões. Até 80 threads atendem as chamadas aos postos.
    Cem clientes geram até 400 chamadas iniciais. A fila conta no timeout de 1 s por posto.
    As rajadas locais não medem a capacidade sustentada.</p>""", total=3)

    rede = [base] + [g for g in grupos if g["cenario"] == "rede"]
    lento = fase("lento")
    etapas = [("Falha dupla","falha"),("Bloqueio","bloqueio"),
              ("Sondagem","sondagem"),("Recuperado","recuperado")]
    html += pagina(2, "Rede lenta e falhas simultâneas", f"""
    <h2>02 &nbsp; Atraso no caminho do cliente</h2>
    <p>Dez usuários, três rodadas por atraso. Cada cliente aguardou metade do valor antes do envio e
    metade após a resposta. O tempo HTTP mede só a operação entre essas esperas. A rede é simulada em loopback.</p>
    {tabela("Ida e volta|Consultas|HTTP médio|Total médio|P95 total|Completas",
            [[str(g["rede_ms"])+" ms", g["consultas"],g["http_ms"],g["media_ms"],g["p95_ms"],
              g["completas"]] for g in rede])}
    {figura(3,"Tempo médio percebido pelo cliente (ms)",[(str(g["rede_ms"])+" ms de rede",g["media_ms"]) for g in rede])}
    <p>Com {rede[-1]["rede_ms"]} ms adicionais, o cliente mediu {fmt(rede[-1]["media_ms"])} ms em média.
    O timeout dos postos começa no agregador, depois da espera de ida. Variações do escalonamento local
    também influenciam o tempo HTTP.</p>
    <h2>03 &nbsp; Atraso dentro do serviço e queda do posto mais barato</h2>
    <p>Ao ajustar apenas D para 800 ms, a média passou de {fmt(base["media_ms"])} para {fmt(lento["media_ms"])} ms.
    Foram {lento["completas"]} de {lento["consultas"]} consultas completas. Em seguida, desligamos A e
    aumentamos D para 1.500 ms. Cada etapa abaixo recebeu dez clientes.</p>
    {tabela("Etapa|Completas|Parciais|Média (ms)|Timeouts|Retries|Bloqueios",
            [[nome]+[fase(chave)[k] for k in ("completas","parciais","media_ms","timeouts","retries","bloqueios")]
             for nome,chave in etapas])}
    <aside>B e C continuaram respondendo na falha dupla. Com os circuitos de A e D abertos, o tempo médio caiu
    de {fmt(fase("falha")["media_ms"])} para {fmt(fase("bloqueio")["media_ms"])} ms.
    Cada posto bloqueado economizou uma chamada por usuário.</aside>
    <p>Restauramos os atrasos iniciais e aguardamos a pausa de 5 s. O estado HALF-OPEN permitiu
    {fase("sondagem")["sondagens"]} sondagens, uma por serviço afetado. As consultas que encontraram a sondagem
    em curso receberam resultados parciais. Na rodada seguinte, {fase("recuperado")["completas"]} de 10 consultas
    receberam os quatro preços sem reiniciar o agregador.</p>""", total=3)

    disputa, reenvio = dados["disputa"], dados["reenvio"]
    limite = disputa["aprovados"]
    selecionados = [pedidos[i-1] for i in (1, limite//2, limite, limite+1, len(pedidos))]
    preco_total = sum(float(p["total"]) for p in pedidos)
    html += pagina(3, "Reservas em disputa e reenvio", f"""
    <h2>04 &nbsp; {disputa["usuarios"]} clientes disputam 32 L no Horizonte</h2>
    <p>Cada cliente enviou um pedido de {disputa["litros"]} L com um identificador diferente.
    O posto validou e atualizou o saldo sob exclusão mútua. A tabela mostra posições da ordem de processamento.
    Os identificadores de cliente podem mudar a cada execução.</p>
    {tabela("Ordem|Cliente|Resultado|Total (R$)|Saldo (L)|Alternativa",
            [[p["ordem"],p["cliente"],"Aprovado" if p["status"]=="reservado" else "Sem saldo",
              float(p["total"]),p["litros_disponiveis"],p["alternativas"] or "—"] for p in selecionados])}
    {figura(4,"Saldo promocional do Horizonte (L)",[("Início",32)]+[
             ("Pedido "+p["ordem"],int(p["litros_disponiveis"])) for p in selecionados])}
    <aside><strong>{limite} aprovações e {disputa["recusados"]} recusas.</strong>
    As reservas aprovadas somaram R$ {fmt(round(preco_total,2))} ao preço de R$ 5,59/L,
    com economia total de R$ {fmt(disputa["economia"])}. Após o último litro, a consulta mostrou R$ 5,89/L.
    Cada recusa teve valor zero e indicou apenas o Tapajós, ainda com saldo.</aside>
    <h2>05 &nbsp; O posto concluiu o pedido após o timeout</h2>
    <p>Configuramos 1.500 ms de atraso em B e solicitamos 6 L. A conexão do agregador com o posto expirou
    em cerca de 1.100 ms. A primeira resposta chegou ao cliente em {fmt(reenvio["espera_ms"])} ms.
    O histórico confirmou a reserva tardia. Restauramos o atraso e repetimos a solicitação simultaneamente.</p>
    {tabela("Ação|HTTP|Efeito", [
        ["Pedido inicial", reenvio["http_inicial"], "Sem confirmação imediata"],
        [str(reenvio["reenvios"])+" reenvios idênticos",200,"Um único recibo de 6 L"],
        ["Mesmo ID, quantidade diferente",reenvio["conflito"],"Conflito sem nova baixa"]])}
    <p>O histórico ficou com {reenvio["registros"]} registro e o saldo passou de 86 para {reenvio["saldo"]} L.
    A ausência de resposta deixa o resultado da compra em aberto. Reutilizar o identificador original evita
    descontar litros duas vezes. O histórico está em memória e vale até o reinício do serviço.</p>
    <small>Reprodução na raiz da API com <code>python -m experimentos.carga_http</code>.
    Dados em consultas.csv, reservas.csv e resumo.json. Nenhum pagamento foi realizado.</small>""", total=3)
    (pasta/"relatorio.html").write_text(html+"</body></html>", encoding="utf8")


if __name__ == "__main__":
    gerar()
