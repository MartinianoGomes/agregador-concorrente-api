"""Armazenamento em memória das consultas consolidadas, com índice por cidade/combustível."""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from datetime import datetime, timezone

from src.api.schemas.consulta import ConsultaResponse
from src.protocolo import normalizar_cidade

ChaveIndice = tuple[str, str]


class ConsultaStore:
    """Guarda as últimas `max_itens` consultas e as indexa por (cidade normalizada, combustível).

    Thread-safe. Ao passar do limite descarta a consulta mais antiga, também do índice.
    Existe só em memória: reiniciar o servidor apaga tudo.
    """

    def __init__(self, max_itens: int = 1000) -> None:
        self._max_itens = max_itens
        self._registros: OrderedDict[str, ConsultaResponse] = OrderedDict()
        self._indice: dict[ChaveIndice, list[str]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _chave(cidade: str, combustivel: str) -> ChaveIndice:
        return (normalizar_cidade(cidade), combustivel)

    def salvar(self, resp: ConsultaResponse) -> ConsultaResponse:
        """Guarda uma cópia com `consulta_id` e `criada_em` preenchidos e a devolve."""
        salvo = resp.model_copy(
            update={
                "consulta_id": uuid.uuid4().hex,
                "criada_em": datetime.now(timezone.utc).isoformat(),
            }
        )
        chave = self._chave(salvo.consulta.cidade, salvo.consulta.combustivel)
        with self._lock:
            self._registros[salvo.consulta_id] = salvo
            self._indice.setdefault(chave, []).append(salvo.consulta_id)
            while len(self._registros) > self._max_itens:
                self._descartar_mais_antiga()
        return salvo

    def _descartar_mais_antiga(self) -> None:
        """Chamar com o lock já adquirido."""
        antigo_id, antigo = self._registros.popitem(last=False)
        chave = self._chave(antigo.consulta.cidade, antigo.consulta.combustivel)
        ids = self._indice.get(chave, [])
        if antigo_id in ids:
            ids.remove(antigo_id)
        if not ids:
            self._indice.pop(chave, None)

    def obter(self, consulta_id: str) -> ConsultaResponse | None:
        with self._lock:
            return self._registros.get(consulta_id)

    def listar(self, cidade: str, combustivel: str) -> list[ConsultaResponse]:
        """Consultas da chave (cidade normalizada, combustível), da mais recente à mais antiga."""
        with self._lock:
            ids = list(self._indice.get(self._chave(cidade, combustivel), []))
            return [self._registros[i] for i in reversed(ids)]

    def __len__(self) -> int:
        with self._lock:
            return len(self._registros)
