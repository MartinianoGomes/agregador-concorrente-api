"""HTTP client for posto services (GET with query params)."""

import asyncio
from dataclasses import dataclass
from typing import Any

import httpx
from src.api.services.circuito import Circuito

from src.api.core.config import get_settings
from src.api.core.logging import get_logger
from src.api.schemas.consulta import PostoResultado
from src.protocolo import (
    STATUS_INDISPONIVEL,
    STATUS_SUCESSO,
    STATUS_TIMEOUT,
)

log = get_logger(__name__)


@dataclass
class PostoConfig:
    """Configuration for a single posto service."""

    nome: str
    url: str


class PostoClient:
    """Async HTTP client for querying posto services via GET /api/consulta."""

    def __init__(self, postos: list[PostoConfig] | None = None) -> None:
        settings = get_settings()
        self.postos = postos or [
            PostoConfig(nome="A", url=settings.posto_a_url),
            PostoConfig(nome="B", url=settings.posto_b_url),
            PostoConfig(nome="C", url=settings.posto_c_url),
            PostoConfig(nome="D", url=settings.posto_d_url),
        ]
        self.circuitos = {p.nome: Circuito(p.nome, settings.pausa_circuito_s) for p in self.postos}
        self.timeout = settings.timeout_posto_s
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "PostoClient":
        self._client = httpx.AsyncClient(timeout=self.timeout)
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._client:
            await self._client.aclose()

    async def enviar(self, nome, metodo, rota, **kwargs):
        posto = next((p for p in self.postos if p.nome == nome), None)
        if not posto:
            raise LookupError("Posto inexistente")
        if self._client is None:
            raise RuntimeError("Cliente HTTP não inicializado")
        resposta = await self._client.request(metodo, posto.url + rota, **kwargs)
        resposta.raise_for_status()
        return resposta.json()

    async def _make_request(self, posto, combustivel, cidade):
        async def chamada():
            try:
                dados = await self.enviar(
                    posto.nome, "GET", "/api/consulta",
                    params={"combustivel": combustivel, "cidade": cidade},
                )
                resultado = PostoResultado.model_validate(dados)
                if resultado.posto != posto.nome or (
                    resultado.status == STATUS_SUCESSO and resultado.preco is None
                ):
                    raise ValueError("Resposta inconsistente")
                return resultado.model_dump()
            except httpx.TimeoutException:
                return dict(posto=posto.nome, status=STATUS_TIMEOUT, mensagem="Timeout")
            except httpx.HTTPStatusError as exc:
                codigo = exc.response.status_code
                status = STATUS_INDISPONIVEL if codigo in (408, 429) or codigo >= 500 else "erro"
                return dict(posto=posto.nome, status=status, mensagem=f"HTTP {codigo}")
            except httpx.HTTPError as exc:
                return dict(posto=posto.nome, status=STATUS_INDISPONIVEL, mensagem=str(exc))

        circuito = self.circuitos[posto.nome]
        return PostoResultado(**await circuito.consultar(chamada, self.timeout))

    async def consultar_todos(
        self, combustivel: str, cidade: str, concorrente: bool = True
    ) -> list[PostoResultado]:
        """Query all postos, either concurrently or sequentially."""
        if concorrente:
            tasks = [
                self._make_request(posto, combustivel, cidade) for posto in self.postos
            ]
            resultados = await asyncio.gather(*tasks)
        else:
            resultados = []
            for posto in self.postos:
                resultado = await self._make_request(posto, combustivel, cidade)
                resultados.append(resultado)

        # Sort by original posto order for predictable output
        ordem = {po.nome: i for i, po in enumerate(self.postos)}
        resultados.sort(key=lambda r: ordem.get(r.posto, 999))
        return resultados


async def criar_posto_client() -> PostoClient:
    """Factory function for dependency injection."""
    client = PostoClient()
    await client.__aenter__()
    return client