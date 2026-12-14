"""Lotes promocionais simulados por posto, cidade e combustível."""
from decimal import Decimal, ROUND_HALF_UP
from threading import Lock

from src.protocolo import normalizar_cidade


# O CSV contém o preço normal. Os lotes de C e D já foram consumidos.
DESCONTOS = {"A": Decimal("0.30"), "B": Decimal("0.20")}


def capacidade(nome):
    return {"A": 32, "B": 86, "C": 14, "D": 110}.get(nome, 100)


class Promocoes:
    def __init__(self, nome, ofertas, capacidade):
        self.nome = nome
        self.ofertas = ofertas
        self.capacidade = capacidade
        self.saldos = {}
        self.pedidos = {}
        self.lock = Lock()

    def _condicoes(self, chave):
        """Consulta e reserva leem o mesmo preço e saldo sob o lock do posto."""
        normal = Decimal(str(self.ofertas[chave]["preco"])).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        desconto = DESCONTOS.get(self.nome, Decimal(0))
        saldo = self.saldos.get(chave, self.capacidade)
        if saldo <= 0 or not 0 < desconto < normal:
            return normal, normal, 0
        return normal, normal - desconto, saldo

    def consultar(self, cidade, combustivel):
        chave = normalizar_cidade(cidade), combustivel
        oferta = self.ofertas.get(chave)
        if not oferta:
            return dict(posto=self.nome, status="nao_atendida")
        with self.lock:
            normal, preco, saldo = self._condicoes(chave)
        return {
            **oferta,
            "posto": self.nome,
            "status": "sucesso",
            "preco_normal": float(normal),
            "preco": float(preco),
            "desconto_por_litro": float(normal - preco),
            "promocao_ativa": saldo > 0,
            "capacidade_litros": self.capacidade,
            "litros_disponiveis": saldo,
        }

    def reservar(self, pedido_id, cidade, combustivel, litros):
        if type(litros) is not int or litros <= 0:
            raise ValueError("Quantidade inválida")
        chave = normalizar_cidade(cidade), combustivel
        # O último pedido aprovado conserva o desconto mesmo ao esgotar o lote.
        with self.lock:
            anterior = self.pedidos.get(pedido_id)
            if anterior:
                if (anterior["cidade"], anterior["combustivel"], anterior["litros"]) != (*chave, litros):
                    raise ValueError("Identificador já usado em outro pedido")
                return anterior.copy()
            if chave not in self.ofertas:
                raise LookupError("Oferta inexistente")
            normal, preco, saldo = self._condicoes(chave)
            aprovado = saldo >= litros
            if aprovado:
                saldo -= litros
                self.saldos[chave] = saldo
            recibo = dict(
                pedido_id=pedido_id, ordem=len(self.pedidos)+1, posto=self.nome,
                cidade=chave[0], combustivel=combustivel, litros=litros,
                preco_normal=float(normal), preco=float(preco),
                total=float(preco * litros) if aprovado else 0.0,
                economia=float((normal - preco) * litros) if aprovado else 0.0,
                status="reservado" if aprovado else "saldo_insuficiente",
                litros_disponiveis=saldo,
            )
            self.pedidos[pedido_id] = recibo
            return recibo.copy()

    def historico(self):
        with self.lock:
            return [r.copy() for r in self.pedidos.values()]
