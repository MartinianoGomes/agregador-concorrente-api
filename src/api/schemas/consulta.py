"""Schemas for consulta endpoints."""

from typing import Annotated, Literal, Optional
from pydantic import BaseModel, Field, ConfigDict


class ConsultaRequest(BaseModel):
    """Request model for fuel price consultation (agregador -> client)."""

    combustivel: Literal[
        "gasolina_comum",
        "gasolina_aditivada",
        "etanol",
        "diesel_s10",
    ] = Field(..., description="Tipo de combustível")
    cidade: str = Field(..., min_length=1, description="Nome da cidade (Região Norte)")
    estrategia: Literal["sequencial", "concorrente"] = Field(
        default="concorrente", description="Estratégia de consulta aos postos"
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "combustivel": "gasolina_comum",
                "cidade": "Belém",
                "estrategia": "concorrente",
            }
        }
    )


class PostoConsultaRequest(BaseModel):
    """Request model for posto consultation (agregador -> posto HTTP).

    Diferente de ConsultaRequest, NÃO inclui 'estrategia' — a estratégia
    é responsabilidade do agregador, não dos postos individuais.
    """

    combustivel: Literal[
        "gasolina_comum",
        "gasolina_aditivada",
        "etanol",
        "diesel_s10",
    ] = Field(..., description="Tipo de combustível")
    cidade: str = Field(..., min_length=1, description="Nome da cidade (Região Norte)")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "combustivel": "gasolina_comum",
                "cidade": "Belém",
            }
        }
    )


class PostoResultado(BaseModel):
    """Individual posto response."""

    nome: str | None = None
    endereco: str | None = None
    data_coleta: str | None = None
    preco_normal: float | None = Field(None, gt=0, allow_inf_nan=False)
    desconto_por_litro: float = Field(0, ge=0, allow_inf_nan=False)
    promocao_ativa: bool = False
    capacidade_litros: int | None = Field(None, ge=0)
    litros_disponiveis: int | None = Field(None, ge=0)
    tempo_ms: float = 0
    circuito: Literal["CLOSED", "OPEN", "HALF-OPEN"] = "CLOSED"
    tentativas: list[dict] = Field(default_factory=list)
    posto: str = Field(..., description="Identificador do posto (A, B, C, D)")
    preco: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False, description="Preço vigente por litro, promocional enquanto houver saldo")
    status: Literal["sucesso", "nao_atendida", "indisponivel", "timeout", "erro"] = Field(
        ..., description="Status da resposta do posto"
    )
    mensagem: Optional[str] = Field(default=None, description="Mensagem de erro, se houver")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "posto": "A",
                "preco_normal": 5.89,
                "preco": 5.59,
                "desconto_por_litro": 0.30,
                "promocao_ativa": True,
                "capacidade_litros": 32,
                "litros_disponiveis": 32,
                "status": "sucesso",
                "mensagem": None,
            }
        }
    )


class ConsultaResponse(BaseModel):
    """Response model for combined consultation results."""

    graficos: dict[str, str] = Field(default_factory=dict)
    consulta: ConsultaRequest
    resultados: list[PostoResultado] = Field(
        default_factory=list, description="Postos com sucesso, ordenados por preço"
    )
    indisponiveis: list[PostoResultado] = Field(
        default_factory=list, description="Postos sem resposta válida"
    )
    menor_preco: Optional[dict[str, str | float]] = Field(
        default=None, description="Posto com menor preço (posto e preco)"
    )
    tempo_ms: float = Field(..., description="Tempo total da consulta em milissegundos")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "consulta": {
                    "combustivel": "gasolina_comum",
                    "cidade": "Belém",
                    "estrategia": "concorrente",
                },
                "resultados": [
                    {"posto": "B", "preco": 5.75, "preco_normal": 5.95, "desconto_por_litro": 0.20, "promocao_ativa": True, "litros_disponiveis": 86, "status": "sucesso"},
                    {"posto": "A", "preco": 5.89, "preco_normal": 5.89, "promocao_ativa": False, "litros_disponiveis": 0, "status": "sucesso"},
                ],
                "indisponiveis": [
                    {"posto": "C", "preco": None, "status": "nao_atendida", "mensagem": None},
                    {"posto": "D", "preco": None, "status": "timeout", "mensagem": None},
                ],
                "menor_preco": {"posto": "B", "preco": 5.75},
                "tempo_ms": 612.5,
            }
        }
    )


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = "ok"
    service: str = "agregador-combustiveis-api"
    version: str = "1.0.0"

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "ok",
                "service": "agregador-combustiveis-api",
                "version": "1.0.0",
            }
        }
    )

class Pedido(PostoConsultaRequest):
    pedido_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    litros: int = Field(strict=True, gt=0, le=10000)


class Controle(BaseModel):
    duracao_s: int = Field(default=0, strict=True, ge=0, le=300)
    indisponivel: bool = False
    latencia_ms: int = Field(default=0, ge=0, le=30000)


class Disputa(PostoConsultaRequest):
    litros: list[Annotated[int, Field(strict=True, gt=0, le=10000)]] = Field(min_length=2, max_length=30)
