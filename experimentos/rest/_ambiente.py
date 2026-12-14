"""Ambiente dos experimentos REST: 4 postos HTTP + backend FastAPI como processos reais.

Portas próprias (backend 7100, postos 7101–7104) para não colidir com uso manual
(6001–6004/8000) nem com os experimentos TCP (7000–7004).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Any, Iterable

import httpx

from experimentos._comum import DATA, HOST, NOMES_POSTOS, RAIZ, RESULTADOS
from experimentos.rest._analise import eventos_novos, ler_jsonl, portas_ocupadas

PORTA_BACKEND = 7100
PORTAS_POSTOS = {"A": 7101, "B": 7102, "C": 7103, "D": 7104}
PASTA = RESULTADOS / "rest"
LOGS_REST = PASTA / "logs"
TODAS_PORTAS = (PORTA_BACKEND, *PORTAS_POSTOS.values())


class AmbienteRest:
    """Sobe os processos; use como context manager. Encerra só o que iniciou."""

    def __init__(
        self,
        latencia_ms: int = 0,
        ativos: Iterable[str] = NOMES_POSTOS,
        tag: str = "amb",
        cb_espera_s: float | None = None,
    ) -> None:
        self.latencia_ms = latencia_ms
        self.ativos = list(ativos)
        self.tag = tag
        self.cb_espera_s = cb_espera_s
        self.procs: dict[str, subprocess.Popen] = {}
        self._logs: list[Any] = []
        self.base = f"http://{HOST}:{PORTA_BACKEND}"
        self.log_eventos = LOGS_REST / f"{tag}_eventos.jsonl"
        self.http = httpx.Client(timeout=40.0)

    # -- ciclo de vida
    def __enter__(self) -> "AmbienteRest":
        LOGS_REST.mkdir(parents=True, exist_ok=True)
        try:
            ocupadas = portas_ocupadas(TODAS_PORTAS)
            if ocupadas:
                raise RuntimeError(
                    f"Porta(s) {ocupadas} já em uso — há processos de um experimento anterior?"
                )
            self.log_eventos.unlink(missing_ok=True)
            for nome in self.ativos:
                self._subir_posto(nome, self.latencia_ms)
            self._subir_backend()
            for nome in self.ativos:
                self._esperar_health(nome, PORTAS_POSTOS[nome])
            self._esperar_health("BACKEND", PORTA_BACKEND)
        except BaseException:
            self.parar()
            raise
        return self

    def __exit__(self, *exc: Any) -> None:
        self.parar()

    def _subir(self, nome: str, args: list[str], env_extra: dict[str, str] | None = None) -> None:
        log = open(LOGS_REST / f"{self.tag}_{nome}.log", "a", encoding="utf-8")
        self._logs.append(log)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", **(env_extra or {})}
        self.procs[nome] = subprocess.Popen(
            [sys.executable, "-u", *args], cwd=RAIZ, stdout=log, stderr=subprocess.STDOUT, env=env
        )

    def _subir_posto(self, nome: str, latencia_ms: int) -> None:
        self._subir(
            nome,
            [
                "-m", "src.api.services.posto_http", "--nome", nome, "--host", HOST,
                "--porta", str(PORTAS_POSTOS[nome]),
                "--anp", str(DATA / f"anp_posto_{nome.lower()}.csv"),
                "--latencia-ms", str(latencia_ms), "--log", "WARNING",
            ],
        )

    def _subir_backend(self) -> None:
        env = {
            "HOST": HOST,
            "PORT": str(PORTA_BACKEND),
            "LOG_LEVEL": "WARNING",
            "EVENTOS_LOG_PATH": str(self.log_eventos),
            **{f"POSTO_{n}_URL": f"http://{HOST}:{p}" for n, p in PORTAS_POSTOS.items()},
        }
        if self.cb_espera_s is not None:
            env["CB_ESPERA_S"] = str(self.cb_espera_s)
        self._subir("BACKEND", ["-m", "src.api.main"], env)

    def _esperar_health(self, nome: str, porta: int, timeout: float = 120.0) -> None:
        limite = time.monotonic() + timeout
        url = f"http://{HOST}:{porta}/health"
        while time.monotonic() < limite:
            if self.procs[nome].poll() is not None:
                raise RuntimeError(f"{nome} encerrou ao iniciar (veja {LOGS_REST}/{self.tag}_{nome}.log)")
            try:
                if httpx.get(url, timeout=1.0).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        raise RuntimeError(f"{nome} não respondeu /health em {timeout}s")

    def parar_posto(self, nome: str) -> None:
        """Encerra de verdade o processo do posto (sem tocar no backend)."""
        proc = self.procs.get(nome)
        if proc is None or proc.poll() is not None:
            return
        proc.kill()
        proc.wait(timeout=5)

    def iniciar_posto(self, nome: str, latencia_ms: int = 0) -> None:
        """Reinicia o posto na mesma porta/CSV (o backend não é reiniciado)."""
        self.parar_posto(nome)
        self._subir_posto(nome, latencia_ms)
        self._esperar_health(nome, PORTAS_POSTOS[nome])

    def parar(self) -> None:
        self.http.close()
        for proc in self.procs.values():
            if proc.poll() is None:
                proc.terminate()
        for proc in self.procs.values():
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        for log in self._logs:
            log.close()
        self.procs.clear()
        self._logs.clear()
        limite = time.monotonic() + 5.0  # no Windows a porta pode demorar a ser liberada
        while portas_ocupadas(TODAS_PORTAS) and time.monotonic() < limite:
            time.sleep(0.1)

    # -- uso
    @property
    def pid_backend(self) -> int:
        return self.procs["BACKEND"].pid

    def consultar(self, cidade: str, combustivel: str, estrategia: str) -> dict:
        r = self.http.get(
            f"{self.base}/api/consultas/combinar",
            params={"cidade": cidade, "combustivel": combustivel, "estrategia": estrategia},
        )
        r.raise_for_status()
        return r.json()

    def simular(
        self, postos: list[str], indisponivel: bool | None = None, latencia_ms: int | None = None
    ) -> list[dict]:
        corpo: dict[str, Any] = {"postos": postos}
        if indisponivel is not None:
            corpo["indisponivel"] = indisponivel
        if latencia_ms is not None:
            corpo["latencia_ms"] = latencia_ms
        r = self.http.put(f"{self.base}/api/simulacao", json=corpo)
        r.raise_for_status()
        return r.json()

    def estados(self) -> dict[str, dict]:
        r = self.http.get(f"{self.base}/api/postos/estado")
        r.raise_for_status()
        return {e["posto"]: e for e in r.json()}

    def eventos(self) -> list[dict]:
        return ler_jsonl(self.log_eventos)

    def marca(self) -> int:
        return len(self.eventos())

    def config(self) -> dict[str, Any]:
        """Configuração efetiva do backend (padrão, salvo `cb_espera_s`)."""
        from src.api.core.config import Settings

        s = Settings(_env_file=None)
        return {
            "timeout_posto_s": s.timeout_posto_s,
            "retry_tentativas": s.retry_tentativas,
            "retry_espera_s": s.retry_espera_s,
            "cb_limite_falhas": s.cb_limite_falhas,
            "cb_espera_s": self.cb_espera_s if self.cb_espera_s is not None else s.cb_espera_s,
        }


def consultar_medindo(
    amb: AmbienteRest, cidade: str, combustivel: str, estrategia: str
) -> tuple[dict, list[dict]]:
    """Consulta e devolve também os eventos gravados durante ela."""
    m = amb.marca()
    resp = amb.consultar(cidade, combustivel, estrategia)
    return resp, eventos_novos(amb.eventos(), m)
