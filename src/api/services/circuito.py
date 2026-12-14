"""Um circuito por serviço no event loop do agregador."""
import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4

log = logging.getLogger(__name__)
eventos = logging.getLogger("consultas.postos")
INTERVALO = 0.1


def ativar_registro():
    if eventos.handlers:
        return
    pasta = Path("logs")
    pasta.mkdir(exist_ok=True)
    arquivo = RotatingFileHandler(pasta/"consultas.jsonl", maxBytes=5_000_000,
                                  backupCount=3, encoding="utf-8")
    eventos.addHandler(arquivo)
    eventos.setLevel(logging.INFO)
    eventos.propagate = False


class Circuito:
    def __init__(self, nome, pausa=5):
        self.nome = nome
        self.pausa = pausa
        self.ate = 0
        self.testando = False
        self.geracao = 0

    @property
    def estado(self):
        if not self.ate:
            return "CLOSED"
        return "OPEN" if self.ate > time.monotonic() else "HALF-OPEN"

    async def consultar(self, chamada, timeout):
        inicio = time.monotonic()
        estado = self.estado
        teste = estado == "HALF-OPEN"
        tentativas = []
        identificador = uuid4().hex

        def registrar(dados, horario, ms, evento):
            eventos.info(json.dumps(dict(
                id=identificador, posto=self.nome, inicio_utc=horario, evento=evento,
                tentativa=len(tentativas), tempo_ms=ms, status=dados["status"],
                mensagem=dados.get("mensagem"), antes=estado, depois=self.estado,
            ), ensure_ascii=False))

        def resposta(dados):
            return dict(dados, circuito=self.estado, tentativas=tentativas,
                        tempo_ms=round((time.monotonic()-inicio)*1000, 2))

        if estado == "OPEN" or self.testando:
            dados = dict(posto=self.nome, status="indisponivel", mensagem="Circuito bloqueado")
            registrar(dados, datetime.now(timezone.utc).isoformat(), 0, "bloqueio")
            return resposta(dados)

        geracao = self.geracao
        if teste:
            self.testando = True
        try:
            for n in range(2):
                if n:
                    await asyncio.sleep(INTERVALO)
                    if geracao != self.geracao:
                        return resposta(dados)
                horario = datetime.now(timezone.utc).isoformat()
                t = time.monotonic()
                try:
                    dados = await asyncio.wait_for(chamada(), timeout)
                    if not isinstance(dados, dict) or dados.get("status") not in (
                        "sucesso", "nao_atendida", "erro", "indisponivel", "timeout"
                    ):
                        raise ValueError("Resposta inválida")
                except asyncio.TimeoutError:
                    dados = dict(posto=self.nome, status="timeout", mensagem="Timeout")
                except OSError as exc:
                    dados = dict(posto=self.nome, status="indisponivel", mensagem=str(exc))
                except Exception:
                    log.exception("Falha ao consultar %s", self.nome)
                    dados = dict(posto=self.nome, status="erro", mensagem="Resposta inválida")
                ms = round((time.monotonic()-t)*1000, 2)
                evento = "recuperacao" if teste else ("retry" if n else "consulta")
                status = dados["status"]
                tentativas.append(dict(status=status, tempo_ms=ms, evento=evento, inicio_utc=horario))
                temporaria = status in ("timeout", "indisponivel")
                repetir = temporaria and not teste and not n and self.geracao == geracao
                if self.geracao == geracao and not repetir:
                    if temporaria or (teste and status == "erro"):
                        self.geracao += 1
                        self.ate = time.monotonic()+self.pausa
                    else:
                        self.ate = 0
                registrar(dados, horario, ms, evento)
                if not repetir:
                    return resposta(dados)
        finally:
            if teste:
                self.testando = False
