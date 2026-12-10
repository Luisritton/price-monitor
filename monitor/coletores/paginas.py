"""Extrai preço de páginas de produto de lojas comuns (VTEX, Shopify, Nuvemshop, Tray, WooCommerce...).

Ordem das fontes: dados estruturados (JSON-LD schema.org) > meta tags > microdata.
Pix, preço "de" e frete grátis vêm do texto/HTML visível, com travas contra falsos positivos.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup

from monitor.cupons import RegraCupom, da_pagina

# Aceita "R$ 1.299,90", "R$499,9" e o caso real "R$ 836 , 91" (centavos num elemento separado).
RE_DINHEIRO = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:\s*,\s*(\d{1,2}))?")
RE_PIX_PCT = re.compile(r"(\d{1,2})\s*%[^.\n]{0,40}?\bpix\b|\bpix\b[^.\n]{0,40}?(\d{1,2})\s*%", re.I)
RE_FRETE_ACIMA = re.compile(r"frete\s+gr[aá]tis[^$\n]{0,40}?acima\s+de\s*(R\$\s*[\d.,]+)", re.I)
RE_CLASSE_PRECO_DE = re.compile(
    r"(old|list|compare|original|regular|from)[-_]?price|price[-_]?(old|list|compare|original|regular|from)",
    re.I)
PIX_PISO = Decimal("0.75")   # Pix com mais de 25% de desconto: provavelmente é outro produto
JANELA_PIX = 60
ALCANCE_APOS_PRECO = 300     # o Pix do produto aparece logo depois do preço principal
JANELA_PRECO_DE = 80         # o preço "de" aparece logo antes do preço principal


@dataclass
class DadosPagina:
    titulo: str | None = None
    preco: Decimal | None = None
    preco_de: Decimal | None = None
    preco_pix: Decimal | None = None
    disponivel: bool | None = None
    frete_gratis: bool | None = None
    cupons: list[RegraCupom] = field(default_factory=list)


def dinheiro(texto: str) -> Decimal | None:
    m = RE_DINHEIRO.search(texto)
    return _valor(m) if m else None


def _valor(m: re.Match) -> Decimal:
    inteiro = m.group(1).replace(".", "")
    return Decimal(f"{inteiro}.{m.group(2)}" if m.group(2) else inteiro)


def _ancora(texto: str, preco: Decimal) -> int | None:
    """Posição da 1ª vez que o preço principal aparece no texto: ali fica o bloco do produto."""
    for m in RE_DINHEIRO.finditer(texto):
        if _valor(m) == preco:
            return m.start()
    return None


def _decimal(valor) -> Decimal | None:
    if valor is None or valor == "":
        return None
    try:
        return Decimal(str(valor).replace(",", "."))
    except InvalidOperation:
        return None


def _tipos(no: dict) -> list[str]:
    t = no.get("@type", [])
    return t if isinstance(t, list) else [t]


def _produtos_json_ld(soup: BeautifulSoup) -> list[tuple[dict, bool]]:
    """Todos os nós Product, em qualquer profundidade; o bool marca se é o mainEntity da página."""
    achados = []

    def visitar(no, principal=False):
        if isinstance(no, list):
            for x in no:
                visitar(x, principal)
        elif isinstance(no, dict):
            if "Product" in _tipos(no):
                achados.append((no, principal))
            for chave, valor in no.items():
                if isinstance(valor, (dict, list)):
                    visitar(valor, chave == "mainEntity")

    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            visitar(json.loads(tag.string or ""))
        except (json.JSONDecodeError, TypeError):
            continue
    return achados


def _mesma_url(a, b) -> bool:
    return bool(a and b) and str(a).split("?")[0].rstrip("/") == str(b).split("?")[0].rstrip("/")


def _produto_da_pagina(soup, url: str | None) -> dict | None:
    """Escolhe o Product da própria página, não os de vitrines "veja também".

    Lojas Nuvemshop, por exemplo, publicam JSON-LD de produtos relacionados na mesma página.
    """
    produtos = _produtos_json_ld(soup)
    titulo = _meta(soup, "og:title") or (soup.find("h1") and soup.find("h1").get_text(strip=True))
    for criterio in (
        lambda p, principal: principal,
        lambda p, principal: _mesma_url(url, p.get("@id")) or _mesma_url(url, p.get("url")),
        lambda p, principal: bool(titulo) and str(p.get("name", "")).strip().lower() == titulo.strip().lower(),
    ):
        candidatos = [p for p, principal in produtos if criterio(p, principal)]
        if candidatos:
            return candidatos[0]
    return produtos[0][0] if len(produtos) == 1 else None


def _do_json_ld(soup, d: DadosPagina, url: str | None) -> None:
    prod = _produto_da_pagina(soup, url)
    if prod:
        ofertas = prod.get("offers") or []
        ofertas = ofertas if isinstance(ofertas, list) else [ofertas]
        precos, disponiveis = [], []
        for of in ofertas:
            if not isinstance(of, dict):
                continue
            p = _decimal(of.get("price")) or _decimal(of.get("lowPrice"))
            if p is None:   # WooCommerce: preço dentro de priceSpecification (objeto ou lista)
                specs = of.get("priceSpecification") or []
                specs = specs if isinstance(specs, list) else [specs]
                p = min((v for s in specs if isinstance(s, dict) and (v := _decimal(s.get("price")))),
                        default=None)
            if p is not None:
                precos.append(p)
            if "availability" in of:
                disponiveis.append(str(of["availability"]).rstrip("/").endswith("InStock"))
        d.titulo = d.titulo or prod.get("name")
        if precos:
            d.preco = min(precos)
            d.disponivel = any(disponiveis) if disponiveis else None


def _meta(soup, *nomes: str) -> str | None:
    for nome in nomes:
        tag = soup.find("meta", attrs={"property": nome}) or soup.find("meta", attrs={"name": nome})
        if tag and tag.get("content"):
            return tag["content"]
    return None


def _do_html(soup, d: DadosPagina) -> None:
    if d.preco is None:
        d.preco = _decimal(_meta(soup, "product:price:amount", "og:price:amount", "nuvemshop:price"))
    if d.preco is None:
        tag = soup.find(attrs={"itemprop": "price"})
        if tag:
            d.preco = _decimal(tag.get("content")) or dinheiro(tag.get_text())
    if d.titulo is None:
        nome = soup.find(attrs={"itemprop": "name"})
        h1 = soup.find("h1")
        d.titulo = (_meta(soup, "og:title")
                    or (nome and nome.get_text(strip=True))
                    or (h1 and h1.get_text(strip=True))
                    or (soup.title and soup.title.get_text(strip=True)))


def _pix(texto: str, preco: Decimal) -> Decimal | None:
    """Usa a 1ª menção a Pix com valor plausível, a partir do bloco do produto.

    Pega a primeira (e não a menor) porque vitrines de produtos relacionados, mais abaixo,
    também têm "R$ X no Pix".
    """
    ancora = _ancora(texto, preco)
    trecho = texto[ancora: ancora + ALCANCE_APOS_PRECO] if ancora is not None else texto
    piso = preco * PIX_PISO
    def validos(pedaco: str) -> list[Decimal]:
        return [v for v in map(_valor, RE_DINHEIRO.finditer(pedaco)) if piso <= v <= preco]

    for m in re.finditer(r"\bpix\b", trecho, re.I):
        # "R$ 450,00 no Pix" (valor mais próximo antes) ou "no Pix: R$ 450,00" (primeiro depois)
        antes = validos(trecho[max(0, m.start() - JANELA_PIX): m.start()])
        if antes:
            return antes[-1]
        depois = validos(trecho[m.end(): m.end() + JANELA_PIX])
        if depois:
            return depois[0]
    m = RE_PIX_PCT.search(trecho)   # "10% de desconto no Pix" perto do preço
    if m:
        pct = Decimal(m.group(1) or m.group(2))
        if 0 < pct <= 25:
            return (preco * (100 - pct) / 100).quantize(Decimal("0.01"))
    # Faixa no topo do site ("10% de Desconto PIX"): só vale se o valor calculado aparece na página
    # (ex.: "R$ 2.339,91 à vista"). Evita banners de outra coisa, como "MARCA X com 18% off no Pix".
    valores = {_valor(v) for v in RE_DINHEIRO.finditer(texto)}
    for m in RE_PIX_PCT.finditer(texto):
        pct = Decimal(m.group(1) or m.group(2))
        if 0 < pct <= 25 and (pix := (preco * (100 - pct) / 100).quantize(Decimal("0.01"))) in valores:
            return pix
    return None


def _preco_de(soup, texto: str, preco: Decimal) -> Decimal | None:
    ancora = _ancora(texto, preco)
    if ancora is not None:
        # "De: R$ 2.099,90 Por: R$ 899,90": o valor maior logo antes do preço principal
        antes = texto[max(0, ancora - JANELA_PRECO_DE): ancora]
        maiores = [v for v in map(_valor, RE_DINHEIRO.finditer(antes)) if v > preco]
        return maiores[-1] if maiores else None
    tags = soup.find_all(["del", "s", "strike"]) + soup.find_all(class_=RE_CLASSE_PRECO_DE)
    for tag in tags:
        valor = dinheiro(tag.get_text(" "))
        if valor is not None and valor > preco:
            return valor
    return None


def _frete(texto: str, preco: Decimal) -> bool | None:
    m = RE_FRETE_ACIMA.search(texto)
    if m:
        minimo = dinheiro(m.group(1))
        if minimo is not None:
            return preco >= minimo
    return None


def extrair(html: str | bytes, url: str | None = None) -> DadosPagina:
    """`html` em bytes deixa o BeautifulSoup detectar a codificação declarada pela página."""
    soup = BeautifulSoup(html, "html.parser")
    d = DadosPagina()
    _do_json_ld(soup, d, url)
    _do_html(soup, d)
    if d.preco is not None:
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        texto = " ".join(soup.get_text(" ").split())
        d.preco_pix = _pix(texto, d.preco)
        d.preco_de = _preco_de(soup, texto, d.preco)
        d.frete_gratis = _frete(texto, d.preco)
        d.cupons = da_pagina(texto)
    return d
