"""Leitura do registro de eventos do backend."""

from typing import Any

from fastapi import APIRouter, Depends, Query

from src.api.dependencies import get_registro_eventos
from src.api.services.eventos import RegistroEventos

router = APIRouter(prefix="/api/eventos", tags=["eventos"])


@router.get(
    "",
    response_model=list[dict[str, Any]],
    summary="Eventos recentes do backend",
    description=(
        "Tentativas, bloqueios, mudanças de circuito, consultas e simulações, "
        "do mais recente para o mais antigo. Os mesmos eventos vão para o arquivo JSON Lines."
    ),
)
async def listar_eventos(
    posto: str | None = Query(default=None, description="Filtra por posto (A, B, C, D)"),
    tipo: str | None = Query(
        default=None,
        description="Filtra por tipo: tentativa, bloqueada, circuito, consulta, simulacao",
    ),
    limite: int = Query(default=100, ge=1, le=500, description="Máximo de eventos"),
    registro: RegistroEventos = Depends(get_registro_eventos),
) -> list[dict[str, Any]]:
    """Devolve os eventos recentes, com filtros opcionais."""
    return registro.recentes(posto=posto, tipo=tipo, limite=limite)
