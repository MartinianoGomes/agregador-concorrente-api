"""Schemas for consulta endpoints."""

from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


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

    posto: str = Field(..., description="Identificador do posto (A, B, C, D)")
    preco: Optional[float] = Field(default=None, description="Preço do combustível")
    status: Literal["sucesso", "nao_atendida", "indisponivel", "timeout", "erro"] = Field(
        ..., description="Status da resposta do posto"
    )
    mensagem: Optional[str] = Field(default=None, description="Mensagem de erro, se houver")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "posto": "A",
                "preco": 6.19,
                "status": "sucesso",
                "mensagem": None,
            }
        }
    )


class ConsultaResponse(BaseModel):
    """Response model for combined consultation results."""

    consulta_id: Optional[str] = Field(
        default=None, description="Identificador da consulta guardada (uuid hex)"
    )
    criada_em: Optional[str] = Field(
        default=None, description="Momento da consulta, ISO 8601 em UTC"
    )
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
                    {"posto": "B", "preco": 6.09, "status": "sucesso", "mensagem": None},
                    {"posto": "A", "preco": 6.19, "status": "sucesso", "mensagem": None},
                ],
                "indisponiveis": [
                    {"posto": "C", "preco": None, "status": "nao_atendida", "mensagem": None},
                    {"posto": "D", "preco": None, "status": "timeout", "mensagem": None},
                ],
                "menor_preco": {"posto": "B", "preco": 6.09},
                "tempo_ms": 612.5,
            }
        }
    )


class PivotPostoResponse(BaseModel):
    """Uma consulta guardada, reorganizada por posto (todos os postos, com ou sem preço)."""

    consulta_id: str
    consulta: ConsultaRequest
    por_posto: dict[str, PostoResultado] = Field(
        default_factory=dict, description="Resultado de cada posto, chaves em ordem alfabética"
    )
    menor_preco: Optional[dict[str, str | float]] = Field(
        default=None, description="Posto com menor preço (posto e preco)"
    )
    criada_em: Optional[str] = None


class IndiceItem(BaseModel):
    """Resumo de uma consulta guardada, para o índice (cidade, combustível)."""

    consulta_id: str
    estrategia: str
    menor_preco: Optional[dict[str, str | float]] = None
    tempo_ms: float
    criada_em: Optional[str] = None


class PostoEstado(BaseModel):
    """Estado do circuit breaker de um posto."""

    posto: str
    estado: Literal["closed", "open", "half_open"]
    falhas_consecutivas: int
    proxima_tentativa_em_s: Optional[float] = Field(
        default=None, description="Segundos até testar o posto de novo (só com o circuito aberto)"
    )


LATENCIA_MAX_MS = 60000


class SimulacaoUpdate(BaseModel):
    """Alteração parcial da simulação de falhas de um posto."""

    indisponivel: Optional[bool] = Field(
        default=None, description="Simula posto fora do ar (responde status 'indisponivel')"
    )
    latencia_ms: Optional[int] = Field(
        default=None, ge=0, le=LATENCIA_MAX_MS, description="Atraso artificial por consulta (ms)"
    )

    @model_validator(mode="after")
    def _exige_algum_campo(self) -> "SimulacaoUpdate":
        if self.indisponivel is None and self.latencia_ms is None:
            raise ValueError("informe 'indisponivel' e/ou 'latencia_ms'")
        return self


class SimulacaoPosto(BaseModel):
    """Estado atual da simulação de falhas de um posto."""

    posto: str
    indisponivel: bool
    latencia_ms: int


class SimulacaoRequest(BaseModel):
    """Simulação de falhas aplicada a um ou mais postos pelo agregador."""

    postos: list[Literal["A", "B", "C", "D"]] = Field(
        ..., min_length=1, description="Postos afetados (1 a 4)"
    )
    indisponivel: Optional[bool] = Field(default=None, description="Simula posto fora do ar")
    latencia_ms: Optional[int] = Field(
        default=None, ge=0, le=LATENCIA_MAX_MS, description="Atraso artificial por consulta (ms)"
    )

    @model_validator(mode="after")
    def _exige_algum_campo(self) -> "SimulacaoRequest":
        if self.indisponivel is None and self.latencia_ms is None:
            raise ValueError("informe 'indisponivel' e/ou 'latencia_ms'")
        return self


class SimulacaoPostoEstado(BaseModel):
    """Resultado da leitura/alteração da simulação de um posto."""

    posto: str
    ok: bool
    indisponivel: Optional[bool] = None
    latencia_ms: Optional[int] = None
    erro: Optional[str] = Field(default=None, description="Motivo, quando o posto não respondeu")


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