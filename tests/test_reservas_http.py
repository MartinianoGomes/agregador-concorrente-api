"""Integração via ASGI, sem portas externas."""
import asyncio

import httpx

from src.api.dependencies import get_posto_client
from src.api.main import create_app
from src.api.routes.reservas import exigir_demo
from src.api.services.posto_client import PostoClient, PostoConfig
from src.api.services.posto_http import create_app as criar_posto


def test_reservas_e_falhas(tmp_path):
    asyncio.run(executar(tmp_path))


async def executar(tmp_path):
    postos = {}
    for i, nome in enumerate("ABCD"):
        arquivo = tmp_path / f"{nome}.csv"
        arquivo.write_text(
            "Municipio;Produto;Valor de Venda;Data da Coleta;CNPJ da Revenda\n"
            f"BELEM;ETANOL;4,{i}0;10/06/2026;{i}\n", encoding="utf8")
        postos[nome] = httpx.ASGITransport(app=criar_posto(nome, arquivo, 0))

    async def rotear(request):
        return await postos[request.url.host.upper()].handle_async_request(request)

    cliente = PostoClient([PostoConfig(n, "http://"+n) for n in postos])
    app = create_app()
    app.dependency_overrides[get_posto_client] = lambda: cliente
    app.dependency_overrides[exigir_demo] = lambda: None
    consulta = dict(cidade="Belém", combustivel="etanol")
    async with httpx.AsyncClient(transport=httpx.MockTransport(rotear)) as backend, \
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api") as api:
        cliente._client = backend
        url = "/api/consultas/combinar"
        dados = (await api.post(url, json=consulta)).json()
        assert [p["posto"] for p in dados["resultados"]] == list("ABCD")
        assert [p["preco"] for p in dados["resultados"]] == [3.70, 3.90, 4.20, 4.30]
        assert [p["posto"] for p in dados["resultados"] if p["promocao_ativa"]] == ["A", "B"]
        assert dados["graficos"]["precos"].startswith("<svg")
        disputa = await api.post("/api/postos/A/disputa", json=dict(**consulta, litros=[16]*3))
        assert [r["litros_disponiveis"] for r in disputa.json()["pedidos"]] == [16, 0, 0]
        pedido = dict(**consulta, litros=20, pedido_id="abc")
        resposta = await api.post("/api/postos/A/reservas", json=pedido)
        assert [p["posto"] for p in resposta.json()["alternativas"]] == ["B"]
        depois = (await api.post(url, json=consulta)).json()
        assert depois["menor_preco"] == {"posto": "B", "preco": 3.90}
        assert depois["resultados"][1]["preco"] == 4.00
        assert not depois["resultados"][1]["promocao_ativa"]
        controle = "/api/postos/B/controle"
        assert (await api.put(controle, json={"indisponivel": True})).is_success
        parcial = (await api.post(url, json=consulta)).json()
        assert len(parcial["resultados"]) == 3
        assert parcial["indisponiveis"][0]["circuito"] == "OPEN"
        await api.put(controle, json={})
        cliente.circuitos["B"].ate -= 10
        assert len((await api.post(url, json=consulta)).json()["resultados"]) == 4
        comparacao = await api.post("/api/consultas/comparar", json=consulta)
        assert set(comparacao.json()["resultados"]) == {"sequencial", "concorrente"}
