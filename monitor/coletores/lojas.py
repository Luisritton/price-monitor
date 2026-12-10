"""Coletor das páginas de produto em lojas especializadas (descobertas na busca ampla).

Se a loja bloquear o acesso automático (403, captcha, desafio anti-robô), NÃO tentamos driblar:
vira um ErroColeta, que gera o aviso de saúde, e a loja fica de fora até ser revista.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import httpx

from monitor.coletores.base import ErroColeta
from monitor.coletores.paginas import extrair
from monitor.cupons import melhor_cupom, promobit
from monitor.models import Oferta, PaginaLoja, Produto

CABECALHOS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept-Language": "pt-BR,pt;q=0.9",
}
RE_DESAFIO = re.compile(r"captcha|just a moment|cf-challenge|attention required|verifique que você", re.I)


class ColetorLojas:
    def __init__(self, http: httpx.Client | None = None):
        self.http = http or httpx.Client(timeout=30, follow_redirects=True, headers=CABECALHOS)
        self._cache_promobit: dict[str, list] = {}

    def coletar(self, produto: Produto) -> tuple[list[Oferta], list[ErroColeta]]:
        ofertas, erros = [], []
        for pagina in produto.lojas:
            try:
                oferta = self.coletar_pagina(produto, pagina)
            except ErroColeta as e:
                erros.append(e)
                continue
            if oferta:
                ofertas.append(oferta)
        return ofertas, erros

    def coletar_pagina(self, produto: Produto, pagina: PaginaLoja) -> Oferta | None:
        """Oferta da página, ou None se o produto está esgotado."""
        url = str(pagina.url)
        try:
            resp = self.http.get(url)
        except httpx.HTTPError as e:
            raise ErroColeta(pagina.loja, f"falha de conexão ({type(e).__name__})") from e

        if resp.status_code in (401, 403, 429) or (
                resp.status_code == 200 and RE_DESAFIO.search(resp.text[:5000])):
            raise ErroColeta(pagina.loja, "a loja bloqueou o acesso automático")
        if resp.status_code != 200:
            raise ErroColeta(pagina.loja, f"página respondeu HTTP {resp.status_code}")

        dados = extrair(resp.content, url)
        if dados.preco is None:
            raise ErroColeta(pagina.loja, "não achei o preço na página (layout mudou?)")
        if dados.titulo and not produto.corresponde(dados.titulo):
            raise ErroColeta(pagina.loja, f"página não corresponde ao produto: {dados.titulo!r}")
        if dados.disponivel is False:
            return None

        agora = datetime.now(timezone.utc)
        regras = dados.cupons + (self._promobit(pagina.promobit, agora) if pagina.promobit else [])
        return Oferta(
            produto_id=produto.id, loja=pagina.loja, titulo=dados.titulo or produto.nome,
            url=url, preco=dados.preco, preco_de=dados.preco_de, preco_pix=dados.preco_pix,
            cupom=melhor_cupom(regras, dados.preco),
            frete_gratis=dados.frete_gratis, coletado_em=agora,
        )

    def _promobit(self, slug: str, agora: datetime):
        if slug not in self._cache_promobit:   # uma consulta por loja por rodada
            self._cache_promobit[slug] = promobit(slug, self.http, agora)
        return self._cache_promobit[slug]
