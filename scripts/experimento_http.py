"""Experimento HTTP sobre os serviços de demonstração em execução."""
import os
import json
import time
from http.client import HTTPConnection
from html import escape

from scripts.demo_api import PASTA
from src.api.services.graficos import barras


def chamar(rota, dados, metodo="POST"):
    conexao = HTTPConnection("127.0.0.1", int(os.environ.get("PORTA_API", 8000)), timeout=25)
    try:
        conexao.request(metodo, "/api/"+rota, json.dumps(dados), {"Content-Type":"application/json"})
        resposta = conexao.getresponse()
        if resposta.status != 200:
            raise RuntimeError(f"{rota} retornou HTTP {resposta.status}")
        return json.loads(resposta.read())
    finally:
        conexao.close()


def executar():
    consulta = {"cidade":"Belém", "combustivel":"gasolina_comum"}
    comparacao = chamar("consultas/comparar", consulta)["resultados"]
    if any(len(r["resultados"]) != 4 for r in comparacao.values()):
        raise RuntimeError("Comece com os quatro postos disponíveis.")
    fases = dict(comparacao)
    controle = "postos/D/controle"
    try:
        chamar(controle, {"latencia_ms":1500}, "PUT")
        fases["atraso"] = chamar("consultas/combinar", consulta)
        fases["bloqueio"] = chamar("consultas/combinar", consulta)
    finally:
        chamar(controle, {"latencia_ms":390}, "PUT")
    time.sleep(5.2)
    fases["recuperação"] = chamar("consultas/combinar", consulta)
    try:
        chamar(controle, {"indisponivel": True, "duracao_s": 5, "latencia_ms": 390}, "PUT")
        fases["indisponível"] = chamar("consultas/combinar", consulta)
        time.sleep(5.2)
        fases["retorno"] = chamar("consultas/combinar", consulta)
    finally:
        chamar(controle, {"latencia_ms":390}, "PUT")
    PASTA.mkdir(parents=True, exist_ok=True)
    (PASTA/"http.json").write_text(json.dumps(fases, ensure_ascii=False, indent=2), encoding="utf8")
    grafico = barras("Duração total das consultas HTTP (ms)", {k:r["tempo_ms"] for k,r in fases.items()})
    html = """<!doctype html><html lang="pt-BR"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Experimento HTTP · Abastece Norte</title>
    <style>body{max-width:800px;margin:4% auto;padding:18px;background:#f4f7f6;color:#143739;
    font:16px/1.6 Segoe UI,sans-serif}svg{display:block;width:100%;max-width:650px;margin:auto}
    article{padding:18px;background:white;border-radius:14px;margin-bottom:18px}h2{margin:0;font-size:19px}</style>
    <h1>Abastece Norte · Experimento HTTP</h1>
    <p>Belém · Gasolina comum · Dados de teste · Quatro serviços em portas distintas</p>
    <article>""" + grafico + """<p>O posto D passa de 390 para 1.500 ms na terceira consulta.
    A quarta consulta ignora D enquanto o circuito está aberto. Após a recuperação, D fica indisponível por 5 s e volta automaticamente.</p></article>"""
    for fase, r in fases.items():
        postos = r["resultados"]+r["indisponiveis"]
        d = next(p for p in postos if p["posto"] == "D")
        linha = f'{fase.capitalize()} · {r["tempo_ms"]} ms · {len(r["resultados"])}/4 ofertas'
        print(linha, d["status"], d["circuito"], len(d["tentativas"]))
        html += f'<article><h2>{escape(linha)}</h2>'
        for p in sorted(postos, key=lambda p:p["posto"]):
            texto = f'{p["posto"]} · {p["status"]} · {p["tempo_ms"]} ms · {p["circuito"]} · tentativas {len(p["tentativas"])}'
            html += f'<div>{escape(texto)}</div>'
        html += "</article>"
    (PASTA/"http.html").write_text(html+"</html>", encoding="utf8")
    assert fases["indisponível"]["indisponiveis"][0]["status"] == "indisponivel"
    assert len(fases["retorno"]["resultados"]) == 4
    assert fases["atraso"]["indisponiveis"][0]["status"] == "timeout"
    assert fases["bloqueio"]["indisponiveis"][0]["tentativas"] == []
    assert len(fases["recuperação"]["resultados"]) == 4


if __name__ == "__main__":
    executar()
