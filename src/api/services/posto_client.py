"""HTTP client for posto services (GET with query params), com retry e circuit breaker."""

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

import httpx
from pydantic import ValidationError

from src.api.core.config import get_settings
from src.api.core.logging import get_logger
from src.api.schemas.consulta import PostoResultado
from src.api.services.eventos import RegistroEventos
from src.api.services.resiliencia import (
    CircuitBreaker,
    EstadoCircuito,
    ResilienciaConfig,
    esperas_retry,
)
from src.protocolo import (
    COMBUSTIVEIS,
    STATUS_ERRO,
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


@dataclass
class _Tentativa:
    """Resultado de uma tentativa, já classificado para retry e circuit breaker."""

    resultado: PostoResultado
    falha: bool  # o posto está com problema (conta para o circuit breaker)
    repetir: bool  # vale a pena tentar de novo
    tempo_ms: float = 0.0


class PostoClient:
    """Async HTTP client for querying posto services via GET /api/consulta."""

    def __init__(
        self,
        postos: list[PostoConfig] | None = None,
        config: ResilienciaConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
        eventos: RegistroEventos | None = None,
    ) -> None:
        settings = get_settings()
        self.postos = postos or [
            PostoConfig(nome="A", url=settings.posto_a_url),
            PostoConfig(nome="B", url=settings.posto_b_url),
            PostoConfig(nome="C", url=settings.posto_c_url),
            PostoConfig(nome="D", url=settings.posto_d_url),
        ]
        self.timeout = settings.timeout_posto_s
        self.config = config or ResilienciaConfig.from_settings(settings)
        self._transport = transport
        self._relogio = relogio
        self._dormir = dormir
        self._eventos = eventos
        self._client: httpx.AsyncClient | None = None
        self.breakers: dict[str, CircuitBreaker] = {
            p.nome: CircuitBreaker(
                p.nome,
                self.config.cb_limite_falhas,
                self.config.cb_espera_s,
                relogio=relogio,
                ao_mudar=self._registrar_circuito(p.nome),
            )
            for p in self.postos
        }

    def _registrar(self, tipo: str, **campos: Any) -> None:
        """Registra um evento, se houver registro configurado."""
        if self._eventos is not None:
            self._eventos.registrar(tipo, **campos)

    def _registrar_circuito(
        self, posto: str
    ) -> Callable[[EstadoCircuito, EstadoCircuito, int], None]:
        """Callback que transforma cada mudança de estado do circuito em evento."""

        def registrar(de: EstadoCircuito, para: EstadoCircuito, falhas: int) -> None:
            self._registrar(
                "circuito",
                posto=posto,
                de=de.value,
                para=para.value,
                falhas_consecutivas=falhas,
            )

        return registrar

    def estados(self) -> list[dict[str, Any]]:
        """Estado do circuito de cada posto, na ordem dos postos."""
        return [{"posto": p.nome, **self.breakers[p.nome].snapshot()} for p in self.postos]

    async def __aenter__(self) -> "PostoClient":
        self._client = httpx.AsyncClient(timeout=self.timeout, transport=self._transport)
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._client:
            await self._client.aclose()

    async def _tentar_uma_vez(
        self, posto: PostoConfig, combustivel: str, cidade: str
    ) -> _Tentativa:
        """Uma requisição GET a um posto, classificada para retry e circuit breaker."""
        if not self._client:
            raise RuntimeError("PostoClient not initialized. Use async context manager.")

        # Valida combustível localmente antes de fazer a requisição
        if combustivel not in COMBUSTIVEIS:
            log.warning("Posto %s: combustível inválido %s", posto.nome, combustivel)
            return _Tentativa(
                PostoResultado(
                    posto=posto.nome,
                    preco=None,
                    status=STATUS_ERRO,
                    mensagem=f"combustível inválido: {combustivel}",
                ),
                falha=False,
                repetir=False,
            )

        params = {"combustivel": combustivel, "cidade": cidade}
        inicio = time.perf_counter()

        def ms() -> float:
            return (time.perf_counter() - inicio) * 1000

        try:
            response = await self._client.get(
                f"{posto.url}/api/consulta",
                params=params,
                headers={"Accept": "application/json"},
            )
            if response.is_success:
                resultado = self._parse_response(posto.nome, response.json())
                indisponivel = resultado.status == STATUS_INDISPONIVEL
                return _Tentativa(resultado, indisponivel, indisponivel, ms())

            log.warning(
                "Posto %s returned HTTP %d: %s",
                posto.nome,
                response.status_code,
                response.text,
            )
            servidor = response.status_code >= 500
            return _Tentativa(
                PostoResultado(
                    posto=posto.nome,
                    preco=None,
                    status=STATUS_ERRO,
                    mensagem=f"HTTP {response.status_code}",
                ),
                falha=servidor,
                repetir=servidor,
                tempo_ms=ms(),
            )
        except httpx.TimeoutException:
            log.warning("Posto %s timeout after %.1fs", posto.nome, self.timeout)
            return _Tentativa(
                PostoResultado(
                    posto=posto.nome, preco=None, status=STATUS_TIMEOUT, mensagem="Timeout"
                ),
                falha=True,
                repetir=False,  # o timeout já gastou o tempo máximo de espera
                tempo_ms=ms(),
            )
        except httpx.ConnectError as e:
            log.warning("Posto %s connection error: %s", posto.nome, e)
            return _Tentativa(
                PostoResultado(
                    posto=posto.nome,
                    preco=None,
                    status=STATUS_INDISPONIVEL,
                    mensagem="Connection refused",
                ),
                falha=True,
                repetir=True,
                tempo_ms=ms(),
            )
        except (httpx.HTTPError, ValidationError, ValueError) as e:
            log.warning("Posto %s request error: %s", posto.nome, e)
            return _Tentativa(
                PostoResultado(
                    posto=posto.nome, preco=None, status=STATUS_ERRO, mensagem=str(e)
                ),
                falha=True,
                repetir=False,
                tempo_ms=ms(),
            )

    async def _make_request(
        self, posto: PostoConfig, combustivel: str, cidade: str
    ) -> PostoResultado:
        """Consulta um posto: circuit breaker, retry para falhas rápidas e isolamento de erros.

        Nunca levanta por causa do posto: qualquer falha vira um `PostoResultado`.
        """
        if not self._client:
            raise RuntimeError("PostoClient not initialized. Use async context manager.")

        breaker = self.breakers[posto.nome]
        if not breaker.permitir():
            log.warning("Posto %s: circuito aberto, consulta recusada sem requisição", posto.nome)
            self._registrar("bloqueada", posto=posto.nome, erro="circuito aberto")
            return PostoResultado(
                posto=posto.nome,
                preco=None,
                status=STATUS_INDISPONIVEL,
                mensagem="circuito aberto",
            )

        try:
            tentativas = max(1, self.config.retry_tentativas)
            esperas = esperas_retry(tentativas, self.config.retry_espera_s)
            for numero in range(1, tentativas + 1):
                tentativa = await self._tentar_uma_vez(posto, combustivel, cidade)
                log.info(
                    "Posto %s tentativa %d/%d: %s em %.1f ms",
                    posto.nome,
                    numero,
                    tentativas,
                    tentativa.resultado.status,
                    tentativa.tempo_ms,
                )
                status = tentativa.resultado.status
                self._registrar(
                    "tentativa",
                    posto=posto.nome,
                    tentativa=numero,
                    de=tentativas,
                    resultado=status,
                    tempo_ms=round(tentativa.tempo_ms, 1),
                    timeout=status == STATUS_TIMEOUT,
                    erro=(
                        tentativa.resultado.mensagem
                        if status in (STATUS_ERRO, STATUS_TIMEOUT, STATUS_INDISPONIVEL)
                        else None
                    ),
                    cidade=cidade,
                    combustivel=combustivel,
                )
                if not tentativa.repetir or numero == tentativas:
                    break
                await self._dormir(esperas[numero - 1])
        except asyncio.CancelledError:
            breaker.cancelar_teste()
            raise
        except Exception as e:
            log.exception("Posto %s: erro inesperado na consulta", posto.nome)
            breaker.registrar_falha()
            return PostoResultado(
                posto=posto.nome, preco=None, status=STATUS_ERRO, mensagem=type(e).__name__
            )

        if tentativa.falha:
            breaker.registrar_falha()
        else:
            breaker.registrar_sucesso()
        return tentativa.resultado

    async def _simulacao(
        self, posto: PostoConfig, metodo: str, corpo: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """GET/PUT de /admin/simulacao num posto. Sem retry e sem circuit breaker; nunca levanta."""
        if not self._client:
            raise RuntimeError("PostoClient not initialized. Use async context manager.")
        resultado: dict[str, Any] = {
            "posto": posto.nome,
            "ok": False,
            "indisponivel": None,
            "latencia_ms": None,
            "erro": None,
        }
        try:
            resp = await self._client.request(
                metodo, f"{posto.url}/admin/simulacao", json=corpo
            )
            if not resp.is_success:
                return {**resultado, "erro": f"HTTP {resp.status_code}"}
            dados = resp.json()
            return {
                **resultado,
                "ok": True,
                "indisponivel": bool(dados["indisponivel"]),
                "latencia_ms": int(dados["latencia_ms"]),
            }
        except httpx.TimeoutException:
            erro = "Timeout"
        except httpx.ConnectError:
            erro = "Connection refused"
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            erro = str(e) or type(e).__name__
        log.warning("Posto %s: falha ao %s /admin/simulacao: %s", posto.nome, metodo, erro)
        return {**resultado, "erro": erro}

    async def obter_simulacao(self, posto: PostoConfig) -> dict[str, Any]:
        """Lê a simulação de falhas de um posto (indisponibilidade e atraso)."""
        return await self._simulacao(posto, "GET")

    async def aplicar_simulacao(
        self, posto: PostoConfig, indisponivel: bool | None, latencia_ms: int | None
    ) -> dict[str, Any]:
        """Altera a simulação de um posto; só envia os campos que não são nulos."""
        corpo = {
            k: v
            for k, v in (("indisponivel", indisponivel), ("latencia_ms", latencia_ms))
            if v is not None
        }
        return await self._simulacao(posto, "PUT", corpo)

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
        if not self._client:
            raise RuntimeError("PostoClient not initialized. Use async context manager.")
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


async def criar_posto_client(eventos: RegistroEventos | None = None) -> PostoClient:
    """Factory function for dependency injection."""
    client = PostoClient(eventos=eventos)
    await client.__aenter__()
    return client
