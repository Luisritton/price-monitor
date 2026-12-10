"""Cupons: achar, entender as condições e calcular o preço final.

Fontes:
- a própria página do produto (banner "use o cupom X"): CONTA para o alvo;
- Promobit (dados estruturados por loja): só INFORMA na mensagem, porque costuma ser
  "até X% em produtos selecionados" e não dá para garantir que vale para o produto.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

import httpx

from monitor.models import Cupom

RE_PCT = re.compile(r"(\d{1,2})\s*%")
RE_FIXO = re.compile(r"R\$\s*(\d+(?:[.,]\d{2})?)\s*(?:de\s+desconto|off)", re.I)
RE_MINIMO = re.compile(r"(?:acima\s+de|a\s+partir\s+de|m[ií]nim[oa]\s+de)\s*R\$\s*((?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{2})?)", re.I)
RE_TETO = re.compile(r"(?:desconto\s+)?m[aá]ximo\s+(?:ser[aá]\s+)?de\s*R\$\s*((?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{2})?)", re.I)
# "cupom X", "cupom: X", "cupom de desconto X" — o código tem de vir em MAIÚSCULAS
RE_CODIGO = re.compile(r"(?i:cupom)(?:\s+(?i:de\s+desconto))?\s*[:\-]?\s*[\"“”']?([A-Z][A-Z0-9]{3,19})\b")
RE_PCT_NO_CODIGO = re.compile(r"[A-Z]{3,}(\d{1,2})$")   # BEMVINDO10, NATAL15 (não "BT2026" nem "A10")
NAO_CODIGO = {"CUPOM", "DESCONTO", "FRETE", "GRATIS", "OFF", "APLICAR", "VALIDO", "INVALIDO", "PIX"}
OBSERVACOES = {"primeira compra": r"primeira\s+compra", "só no app": r"\bapp\b|aplicativo",
               "produtos selecionados": r"selecionad", "não acumulativo": r"n[aã]o\s+acumul"}
JANELA = 120
# Cupom de agregador só conta para o alvo se valer para a loja toda e não tiver restrição de produto.
# "primeira compra", "só no app" e "não acumulativo" NÃO são restrição: parte-se de um
# cliente novo na loja; essas condições só aparecem como observação na mensagem.
RE_LOJA_TODA = re.compile(r"tod[oa]s?\s+(?:o\s+site|a\s+loja|os\s+produtos)|site\s+todo|loja\s+toda|"
                          r"qualquer\s+produto|sitewide", re.I)
RE_RESTRICAO = re.compile(r"selecionad|exceto|exce[çc][ãa]o|\bat[ée]\s*\d{1,2}\s*%|categoria|"
                          r"linha\s+espec|marcas?\s+(?:espec|participantes)", re.I)


def _br(txt: str) -> Decimal:
    return Decimal(txt.replace(".", "").replace(",", ".")) if "," in txt else Decimal(txt.replace(",", "."))


@dataclass
class RegraCupom:
    codigo: str
    fonte: str
    percentual: Decimal | None = None
    valor_fixo: Decimal | None = None
    minimo: Decimal | None = None
    maximo_desconto: Decimal | None = None
    observacao: str = ""
    da_loja: bool = False          # anunciado na própria página do produto
    vale_loja_toda: bool = False   # agregador, mas explicitamente para o site todo e sem restrição
    estimado: bool = False         # percentual deduzido do número no fim do código

    @property
    def conta_para_alvo(self) -> bool:
        return self.da_loja or self.vale_loja_toda


def interpretar(codigo: str, texto: str, fonte: str, da_loja: bool = False) -> RegraCupom:
    r = RegraCupom(codigo=codigo, fonte=fonte, da_loja=da_loja)
    r.vale_loja_toda = bool(RE_LOJA_TODA.search(texto)) and not RE_RESTRICAO.search(texto)
    if m := RE_FIXO.search(texto):
        r.valor_fixo = _br(m.group(1))
    elif m := RE_PCT.search(texto):
        r.percentual = Decimal(m.group(1))
    for m in RE_MINIMO.finditer(texto):
        # "compras acima de R$ 1.000 o desconto máximo será de R$ 150" é teto, não mínimo
        mesma_frase = re.split(r"[.;\n]", texto[m.end(): m.end() + 40])[0]
        if not re.search(r"m[aá]ximo", mesma_frase, re.I):
            r.minimo = _br(m.group(1))
            break
    if m := RE_TETO.search(texto):
        r.maximo_desconto = _br(m.group(1))
    r.observacao = ", ".join(n for n, padrao in OBSERVACOES.items() if re.search(padrao, texto, re.I))
    return r


def aplicar(regra: RegraCupom, preco: Decimal) -> Cupom | None:
    """Cupom com preço final; None se a compra não atinge o mínimo."""
    if regra.minimo is not None and preco < regra.minimo:
        return None
    desconto = None
    if regra.valor_fixo is not None:
        desconto = regra.valor_fixo
    elif regra.percentual is not None:
        desconto = preco * regra.percentual / 100
    if desconto is not None and regra.maximo_desconto is not None:
        desconto = min(desconto, regra.maximo_desconto)
    final = None if desconto is None else (preco - desconto).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return Cupom(codigo=regra.codigo, preco_final=final, fonte=regra.fonte,
                 observacao=regra.observacao or None, conta_para_alvo=regra.conta_para_alvo,
                 estimado=regra.estimado and final is not None)


def melhor_cupom(regras: list[RegraCupom], preco: Decimal) -> Cupom | None:
    cupons = [c for r in regras if (c := aplicar(r, preco))]
    if not cupons:
        return None
    # prefere: conta para o alvo > tem preço calculado > menor preço
    return min(cupons, key=lambda c: (not c.conta_para_alvo, c.preco_final is None,
                                      c.preco_final or preco))


def da_pagina(texto: str) -> list[RegraCupom]:
    regras: dict[str, RegraCupom] = {}
    for m in RE_CODIGO.finditer(texto):
        codigo = m.group(1)
        if codigo in NAO_CODIGO or codigo in regras:
            continue
        trecho = texto[max(0, m.start() - 40): m.end() + JANELA]
        regra = interpretar(codigo, trecho, fonte="página da loja", da_loja=True)
        # Sem desconto escrito na página: "BEMVINDO10" provavelmente é 10%. Só da página da loja.
        if regra.percentual is None and regra.valor_fixo is None and (n := RE_PCT_NO_CODIGO.search(codigo)):
            regra.percentual, regra.estimado = Decimal(n.group(1)), True
        regras[codigo] = regra
    return list(regras.values())


def promobit(slug: str, http: httpx.Client, agora: datetime) -> list[RegraCupom]:
    """Cupons ativos da loja no Promobit. Falhas aqui nunca derrubam a coleta."""
    try:
        resp = http.get(f"https://www.promobit.com.br/cupons/loja/{slug}/")
        resp.raise_for_status()
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', resp.text, re.S)
        cupons = json.loads(m.group(1))["props"]["pageProps"]["serverCoupons"]["coupons"]
    except (httpx.HTTPError, AttributeError, KeyError, TypeError, json.JSONDecodeError):
        return []

    regras = []
    for c in cupons:
        if not c.get("couponCode") or c.get("couponStatusName") != "APPROVED":
            continue
        ate = c.get("couponUntil")
        if ate and datetime.strptime(ate, "%Y-%m-%dT%H:%M:%S%z") < agora:
            continue
        texto = " ".join(str(c.get(k) or "") for k in ("couponDiscount", "couponDiscountOn",
                                                         "couponInstructions", "couponTitle"))
        regras.append(interpretar(c["couponCode"], texto, fonte="Promobit"))
    return regras
