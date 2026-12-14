"""Agregador business logic service for FastAPI backend."""

import time
from src.api.services.graficos import graficos

from src.api.core.config import get_settings
from src.api.core.logging import get_logger
from src.api.schemas.consulta import ConsultaRequest, ConsultaResponse, PostoResultado
from src.api.services.posto_client import PostoClient
from src.protocolo import (
    STATUS_SUCESSO,
    ESTRATEGIA_CONCORRENTE,
)

log = get_logger(__name__)


class AgregadorService:
    """Service for coordinating fuel price consultations across postos."""

    def __init__(self, posto_client: PostoClient) -> None:
        self.posto_client = posto_client
        self.settings = get_settings()

    def _consolidar(
        self, respostas_brutas: list[PostoResultado]
    ) -> tuple[list[PostoResultado], list[PostoResultado], dict[str, str | float] | None]:
        """Separa sucesso (ranking) de indisponíveis e identifica o menor preço."""
        sucessos = [r for r in respostas_brutas if r.status == STATUS_SUCESSO]
        indisponiveis = [r for r in respostas_brutas if r.status != STATUS_SUCESSO]
        sucessos.sort(key=lambda r: r.preco if r.preco is not None else float("inf"))
        menor = (
            {"posto": sucessos[0].posto, "preco": sucessos[0].preco}
            if sucessos
            else None
        )
        return sucessos, indisponiveis, menor

    async def executar_consulta(self, request: ConsultaRequest) -> ConsultaResponse:
        """Execute a fuel price consultation across all postos."""
        concorrente = request.estrategia == ESTRATEGIA_CONCORRENTE

        t0 = time.perf_counter()
        brutas = await self.posto_client.consultar_todos(
            combustivel=request.combustivel,
            cidade=request.cidade,
            concorrente=concorrente,
        )
        tempo_ms = round((time.perf_counter() - t0) * 1000, 1)

        sucessos, indisponiveis, menor = self._consolidar(brutas)

        log.info(
            "consulta cidade=%s combustivel=%s estrategia=%s tempo_ms=%.1f sucessos=%d",
            request.cidade,
            request.combustivel,
            request.estrategia,
            tempo_ms,
            len(sucessos),
        )

        return ConsultaResponse(
            graficos=graficos(
                [r.model_dump() for r in sucessos], {r.posto: r.tempo_ms for r in brutas}
            ),
            consulta=request,
            resultados=sucessos,
            indisponiveis=indisponiveis,
            menor_preco=menor,
            tempo_ms=tempo_ms,
        )


def get_agregador_service(posto_client: PostoClient) -> AgregadorService:
    """Factory function for dependency injection."""
    return AgregadorService(posto_client)