"""HTTP client for posto services (GET with query params)."""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import ValidationError

from src.api.core.config import get_settings
from src.api.core.logging import get_logger
from src.api.schemas.consulta import PostoResultado
from src.protocolo import (
    STATUS_ERRO,
    STATUS_INDISPONIVEL,
    STATUS_NAO_ATENDIDA,
    STATUS_SUCESSO,
    STATUS_TIMEOUT,
    normalizar_cidade,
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
        self.timeout = settings.timeout_posto_s
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "PostoClient":
        self._client = httpx.AsyncClient(timeout=self.timeout)
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._client:
            await self._client.aclose()

    async def _make_request(
        self, posto: PostoConfig, combustivel: str, cidade: str
    ) -> PostoResultado:
        """Make HTTP GET request to a single posto with query params."""
        if not self._client:
            raise RuntimeError("PostoClient not initialized. Use async context manager.")

        # Valida combustível localmente antes de fazer a requisição
        from src.protocolo import COMBUSTIVEIS
        if combustivel not in COMBUSTIVEIS:
            log.warning("Posto %s: combustível inválido %s", posto.nome, combustivel)
            return PostoResultado(
                posto=posto.nome,
                preco=None,
                status=STATUS_ERRO,
                mensagem=f"combustível inválido: {combustivel}",
            )

        params = {
            "combustivel": combustivel,
            "cidade": cidade,
        }

        try:
            start = time.perf_counter()
            response = await self._client.get(
                f"{posto.url}/api/consulta",
                params=params,
                headers={"Accept": "application/json"},
            )
            elapsed_ms = (time.perf_counter() - start) * 1000

            if response.is_success:
                data = response.json()
                return self._parse_response(posto.nome, data)
            else:
                log.warning(
                    "Posto %s returned HTTP %d: %s",
                    posto.nome,
                    response.status_code,
                    response.text,
                )
                return PostoResultado(
                    posto=posto.nome,
                    preco=None,
                    status=STATUS_ERRO,
                    mensagem=f"HTTP {response.status_code}",
                )

        except httpx.TimeoutException:
            log.warning("Posto %s timeout after %.1fs", posto.nome, self.timeout)
            return PostoResultado(
                posto=posto.nome, preco=None, status=STATUS_TIMEOUT, mensagem="Timeout"
            )
        except httpx.ConnectError as e:
            log.warning("Posto %s connection error: %s", posto.nome, e)
            return PostoResultado(
                posto=posto.nome,
                preco=None,
                status=STATUS_INDISPONIVEL,
                mensagem="Connection refused",
            )
        except (httpx.HTTPError, ValidationError, ValueError) as e:
            log.warning("Posto %s request error: %s", posto.nome, e)
            return PostoResultado(
                posto=posto.nome,
                preco=None,
                status=STATUS_ERRO,
                mensagem=str(e),
            )

    def _parse_response(self, posto_nome: str, data: dict[str, Any]) -> PostoResultado:
        """Parse and validate posto response."""
        status = data.get("status", STATUS_ERRO)

        if status == STATUS_SUCESSO:
            preco = data.get("preco")
            if preco is not None:
                return PostoResultado(
                    posto=posto_nome,
                    preco=float(preco),
                    status=STATUS_SUCESSO,
                    mensagem=None,
                )

        # Non-success statuses
        mensagem = data.get("mensagem")
        return PostoResultado(
            posto=posto_nome,
            preco=None,
            status=status,
            mensagem=mensagem,
        )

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