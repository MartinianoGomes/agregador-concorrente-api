"""Agregador business logic service for FastAPI backend."""

import time
import logging
from typing import Any

from src.api.core.config import get_settings
from src.api.core.logging import get_logger
from src.api.schemas.consulta import ConsultaRequest, ConsultaResponse, PostoResultado
from src.api.services.consulta_store import ConsultaStore
from src.api.services.eventos import RegistroEventos
from src.api.services.posto_client import PostoClient
from src.protocolo import ESTRATEGIA_CONCORRENTE, STATUS_NAO_ATENDIDA, consolidar

log = get_logger(__name__)


class AgregadorService:
    """Service for coordinating fuel price consultations across postos."""

    def __init__(
        self,
        posto_client: PostoClient,
        store: ConsultaStore,
        eventos: RegistroEventos | None = None,
    ) -> None:
        self.posto_client = posto_client
        self.store = store
        self.eventos = eventos
        self.settings = get_settings()

    def _consolidar(
        self, respostas_brutas: list[PostoResultado]
    ) -> tuple[list[PostoResultado], list[PostoResultado], dict[str, str | float] | None]:
        """Separa sucesso (ranking) de indisponíveis e identifica o menor preço."""
        sucessos, indisponiveis, menor = consolidar(
            [r.model_dump() for r in respostas_brutas]
        )
        return (
            [PostoResultado(**d) for d in sucessos],
            [PostoResultado(**d) for d in indisponiveis],
            menor,
        )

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

        resposta = ConsultaResponse(
            consulta=request,
            resultados=sucessos,
            indisponiveis=indisponiveis,
            menor_preco=menor,
            tempo_ms=tempo_ms,
        )
        # Só chega aqui se a consulta e a consolidação deram certo.
        salva = self.store.salvar(resposta)
        self._registrar_consulta(salva, len(sucessos), indisponiveis)
        return salva

    def _registrar_consulta(
        self,
        resposta: ConsultaResponse,
        sucessos: int,
        indisponiveis: list[PostoResultado],
    ) -> None:
        """Registra o evento `consulta`. É parcial se alguém respondeu e algum posto falhou."""
        if self.eventos is None:
            return
        falhou = any(r.status != STATUS_NAO_ATENDIDA for r in indisponiveis)
        self.eventos.registrar(
            "consulta",
            consulta_id=resposta.consulta_id,
            cidade=resposta.consulta.cidade,
            combustivel=resposta.consulta.combustivel,
            estrategia=resposta.consulta.estrategia,
            tempo_ms=resposta.tempo_ms,
            sucessos=sucessos,
            indisponiveis=[{"posto": r.posto, "status": r.status} for r in indisponiveis],
            parcial=sucessos > 0 and falhou,
        )


def get_agregador_service(
    posto_client: PostoClient,
    store: ConsultaStore,
    eventos: RegistroEventos | None = None,
) -> AgregadorService:
    """Factory function for dependency injection."""
    return AgregadorService(posto_client, store, eventos)