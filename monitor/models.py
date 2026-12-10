"""Modelos de domínio: o que monitoramos (Produto) e o que encontramos (Oferta)."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from pydantic import AnyHttpUrl, BaseModel, Field, field_validator


def normalizar(texto: str) -> str:
    """Minúsculas e sem acentos, para comparar títulos de anúncios."""
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def _contem_termo(titulo_norm: str, termo: str) -> bool:
    padrao = r"(?<!\w)" + re.escape(normalizar(termo)) + r"(?!\w)"
    return re.search(padrao, titulo_norm) is not None


class PaginaLoja(BaseModel):
    """Página de um produto numa loja específica (descoberta na busca ampla)."""
    loja: str
    url: AnyHttpUrl
    promobit: str | None = None     # slug da loja em promobit.com.br/cupons/loja/<slug>/
    so_no_pc: bool = False          # a loja bloqueia o GitHub: só é consultada pela rodada do PC (--pc)


class Produto(BaseModel):
    id: str = Field(min_length=1)
    nome: str
    preco_alvo: Decimal = Field(gt=0)
    busca: str | None = None           # texto da busca nas lojas; padrão = nome
    obrigatorio: list[str] = Field(min_length=1)
    proibido: list[str] = Field(default_factory=list)
    lojas: list[PaginaLoja] = Field(default_factory=list)
    ativo: bool = True

    @field_validator("obrigatorio")
    @classmethod
    def _sem_termos_vazios(cls, termos: list[str]) -> list[str]:
        if any(not t.strip() for t in termos):
            raise ValueError("termo obrigatório vazio")
        return termos

    def para_ambiente(self, pc: bool) -> "Produto":
        """Cópia com as lojas deste ambiente: o PC consulta todas; a nuvem (GitHub) pula as `so_no_pc`."""
        return self.model_copy(update={"lojas": [l for l in self.lojas if pc or not l.so_no_pc]})

    def corresponde(self, titulo: str) -> bool:
        """O anúncio é deste produto? Todas as palavras obrigatórias e nenhuma proibida."""
        t = normalizar(titulo)
        return (all(_contem_termo(t, termo) for termo in self.obrigatorio)
                and not any(_contem_termo(t, termo) for termo in self.proibido))


class Cupom(BaseModel):
    codigo: str
    preco_final: Decimal | None = None   # None = desconto não informado
    fonte: str | None = None             # ex.: "página da loja", "Promobit"
    observacao: str | None = None        # ex.: "primeira compra, só no app"
    conta_para_alvo: bool = True         # cupom de agregador só informa, não dispara alerta
    estimado: bool = False               # desconto deduzido do código (ex.: BEMVINDO10 = 10%)


class Oferta(BaseModel):
    """Um anúncio encontrado numa loja, já confirmado como sendo o produto."""
    produto_id: str
    loja: str
    titulo: str
    url: str
    preco: Decimal                      # preço normal do produto, sem frete
    preco_de: Decimal | None = None     # preço "de" anunciado pela loja
    preco_pix: Decimal | None = None
    cupom: Cupom | None = None
    frete_gratis: bool | None = None    # None = não deu para saber
    coletado_em: datetime

    @property
    def melhor_preco(self) -> Decimal:
        cupom = self.cupom.preco_final if self.cupom and self.cupom.conta_para_alvo else None
        candidatos = [self.preco, self.preco_pix, cupom]
        return min(p for p in candidatos if p is not None)

    def desconto_sobre(self, referencia: Decimal) -> Decimal:
        """Percentual de desconto do melhor preço em relação a uma referência."""
        pct = (referencia - self.melhor_preco) / referencia * 100
        return pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
