"""Contrato comum dos coletores de preço (Mercado Livre, lojas especializadas...)."""
from __future__ import annotations

from typing import Protocol

from monitor.models import Oferta, Produto


class ErroColeta(Exception):
    """A loja não pôde ser consultada (bloqueio, layout mudou, token inválido...).

    Vira o aviso de saúde "parei de monitorar a loja X" (no máximo 1x/dia por loja).
    """

    def __init__(self, loja: str, motivo: str):
        self.loja = loja
        self.motivo = motivo
        super().__init__(f"{loja}: {motivo}")


class Coletor(Protocol):
    nome: str

    def coletar(self, produto: Produto) -> list[Oferta]:
        """Ofertas novas, de vendedor confiável, que correspondem ao produto."""
        ...
