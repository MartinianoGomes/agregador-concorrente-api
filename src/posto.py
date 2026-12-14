"""Servidor TCP de um Posto de Combustíveis.

Cada instância representa uma rede com pontos de venda em cidades da Região
Norte. A base de preços é carregada no startup do processo e indexada por
(cidade_normalizada, combustível) para resposta em tempo constante.

Uso:
    python -m src.posto --nome A --porta 6001 --anp data/anp_posto_a.csv
    python -m src.posto --nome B --porta 6002 --anp data/anp_posto_b.csv
    python -m src.posto --nome C --porta 6003 --anp data/anp_posto_c.csv
    python -m src.posto --nome D --porta 6004 --anp data/anp_posto_d.csv

Opcional: `--latencia-ms N` injeta um atraso artificial em cada resposta,
usado no Experimento 3 (comparação sequencial × concorrente com latência).
"""

from __future__ import annotations

import argparse
import csv
import logging
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

from src import protocolo as p

log = logging.getLogger("posto")


# ---------- Carregamento da base ----------
def carregar_base_precos(csv_path: Path) -> dict[tuple[str, str], float]:
    return {k: v["preco"] for k, v in carregar_ofertas(csv_path).items()}


def carregar_ofertas(csv_path: Path) -> dict[tuple[str, str], dict]:
    """Carrega os preços mais recentes de cada estabelecimento."""

    mapa_combustiveis = {
        "GASOLINA": "gasolina_comum",
        "GASOLINA ADITIVADA": "gasolina_aditivada",
        "ETANOL": "etanol",
        "DIESEL S10": "diesel_s10",
    }

    # Última coleta de cada estabelecimento, cidade e combustível.
    ultimas_coletas = {}

    with csv_path.open(encoding="utf-8", newline="") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=";")

        for linha in leitor:
            cidade = p.normalizar_cidade(linha["Municipio"])
            produto = linha["Produto"].strip().upper()
            combustivel = mapa_combustiveis.get(produto)

            if combustivel is None:
                continue

            cnpj = "".join(c for c in linha["CNPJ da Revenda"] if c.isdigit())

            try:
                preco = float(linha["Valor de Venda"].replace(",", "."))
                data = datetime.strptime(linha["Data da Coleta"], "%d/%m/%Y").date()
            except (ValueError, TypeError) as erro:
                log.warning(
                    "Registro ignorado na linha %d de %s: %s",
                    leitor.line_num, csv_path.name, erro,
                )
                continue

            chave = (cnpj, cidade, combustivel)

            if chave not in ultimas_coletas or data > ultimas_coletas[chave][0]:
                endereco = ", ".join(filter(None, (
                    linha.get("Nome da Rua") or linha.get("Endereco"),
                    linha.get("Numero Rua"), linha.get("Bairro"),
                )))
                ultimas_coletas[chave] = data, dict(
                    preco=preco, data_coleta=data.isoformat(),
                    nome=linha.get("Revenda") or None, endereco=endereco or None,
                )

    base = {}
    for (_, cidade, combustivel), (_, oferta) in ultimas_coletas.items():
        chave = (cidade, combustivel)
        if chave not in base or oferta["preco"] < base[chave]["preco"]:
            base[chave] = oferta
    return base


# ---------- Handler de cada conexão ----------
def tratar_conexao(
    conn: socket.socket,
    addr: tuple[str, int],
    *,
    nome_posto: str,
    base: dict[tuple[str, str], float],
    latencia_ms: int,
) -> None:
    """Lê uma requisição, consulta a base e responde."""
    with conn:
        try:
            msg = p.receber_json(conn)
        except (ConnectionError, ValueError) as e:
            log.warning("[%s] erro ao ler requisição de %s: %s", nome_posto, addr, e)
            return

        ok, erro = p.validar_requisicao_consulta(msg)
        if not ok:
            resposta = {"posto": nome_posto, "status": p.STATUS_ERRO, "mensagem": erro}
            p.enviar_json(conn, resposta)
            return

        cidade_norm = p.normalizar_cidade(msg["cidade"])
        combustivel = msg["combustivel"]

        if latencia_ms > 0:
            time.sleep(latencia_ms / 1000.0)

        preco = base.get((cidade_norm, combustivel))
        if preco is None:
            resposta = {
                "posto": nome_posto,
                "cidade": msg["cidade"],
                "status": p.STATUS_NAO_ATENDIDA,
            }
        else:
            resposta = {
                "posto": nome_posto,
                "cidade": msg["cidade"],
                "combustivel": combustivel,
                "preco": preco,
                "status": p.STATUS_SUCESSO,
            }
        p.enviar_json(conn, resposta)
        log.info("[%s] %s %s -> %s", nome_posto, cidade_norm, combustivel, resposta["status"])


# ---------- Server loop ----------
def rodar(host: str, porta: int, nome_posto: str, anp_csv: Path, latencia_ms: int) -> None:
    base = carregar_base_precos(anp_csv)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as servidor:
        servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        servidor.bind((host, porta))
        servidor.listen(16)
        log.info(
            "[%s] Posto no ar em %s:%d — %d entradas na base",
            nome_posto, host, porta, len(base),
        )
        while True:
            conn, addr = servidor.accept()
            t = threading.Thread(
                target=tratar_conexao,
                args=(conn, addr),
                kwargs={"nome_posto": nome_posto, "base": base, "latencia_ms": latencia_ms},
                daemon=True,
            )
            t.start()


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor TCP de um posto de combustíveis.")
    parser.add_argument("--nome", required=True, help="Nome do posto (ex.: A, B, C, D)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--porta", type=int, required=True)
    parser.add_argument("--anp", type=Path, required=True, help="Caminho do CSV com o recorte da ANP")
    parser.add_argument("--latencia-ms", type=int, default=0, help="Atraso artificial por consulta (ms)")
    parser.add_argument("--log", default="INFO", help="Nível de log: DEBUG, INFO, WARNING, ERROR")
    args = parser.parse_args()

    logging.basicConfig(
        level=args.log,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )
    try:
        rodar(args.host, args.porta, args.nome, args.anp, args.latencia_ms)
    except KeyboardInterrupt:
        log.info("[%s] Encerrando por Ctrl+C", args.nome)


if __name__ == "__main__":
    main()
