"""Coletor do Mercado Livre via API oficial.

A API exige token (sem token tudo volta 403) e o site bloqueia robôs, por isso usamos OAuth:
- access_token dura 6 horas;
- refresh_token é de USO ÚNICO: cada renovação devolve um novo, que precisa ser guardado,
  senão a próxima execução fica sem acesso. Por isso o token fica num TokenStore.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Protocol

import httpx

from monitor.coletores.base import ErroColeta
from monitor.models import Oferta, Produto

API = "https://api.mercadolibre.com"
LOJA = "Mercado Livre"
POR_PAGINA = 50
VENDAS_MINIMAS = 50
NIVEIS_MERCADOLIDER = {"silver", "gold", "platinum"}


class TokenStore(Protocol):
    def carregar(self) -> dict: ...
    def salvar(self, dados: dict) -> None: ...


class ArquivoToken:
    """Guarda o token num JSON local (fora do git). No GitHub, troca-se por outro store."""

    def __init__(self, caminho: str | Path):
        self.caminho = Path(caminho)

    def carregar(self) -> dict:
        return json.loads(self.caminho.read_text(encoding="utf-8"))

    def salvar(self, dados: dict) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.caminho.write_text(json.dumps(dados), encoding="utf-8")


class AutenticacaoML:
    MARGEM_S = 300  # renova 5 min antes de vencer

    def __init__(self, client_id: str, client_secret: str, store: TokenStore,
                 http: httpx.Client | None = None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.store = store
        self.http = http or httpx.Client(timeout=30)

    def access_token(self, forcar_renovacao: bool = False) -> str:
        dados = self.store.carregar()
        if forcar_renovacao or dados.get("expira_em", 0) - self.MARGEM_S <= time.time():
            dados = self._renovar(dados["refresh_token"])
        return dados["access_token"]

    def _renovar(self, refresh_token: str) -> dict:
        resp = self.http.post(f"{API}/oauth/token", data={
            "grant_type": "refresh_token",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": refresh_token,
        }, headers={"accept": "application/json"})
        if resp.status_code != 200:
            raise ErroColeta(LOJA, (
                f"não consegui renovar o acesso (HTTP {resp.status_code}). "
                "Refaça a autorização do app no Mercado Livre."))
        corpo = resp.json()
        dados = {"access_token": corpo["access_token"],
                 "refresh_token": corpo["refresh_token"],
                 "expira_em": time.time() + corpo.get("expires_in", 21600)}
        self.store.salvar(dados)
        return dados


def vendedor_confiavel(usuario: dict, loja_oficial: bool) -> bool:
    """Loja oficial, ou MercadoLíder com reputação verde e ao menos 50 vendas."""
    if loja_oficial:
        return True
    rep = usuario.get("seller_reputation") or {}
    vendas = (rep.get("transactions") or {}).get("completed") or 0
    return (rep.get("level_id") == "5_green"
            and rep.get("power_seller_status") in NIVEIS_MERCADOLIDER
            and vendas >= VENDAS_MINIMAS)


def _dec(valor) -> Decimal | None:
    return None if valor is None else Decimal(str(valor))


class ColetorMercadoLivre:
    nome = LOJA

    def __init__(self, auth: AutenticacaoML, http: httpx.Client | None = None,
                 max_paginas: int = 2):
        self.auth = auth
        self.http = http or httpx.Client(timeout=30)
        self.max_paginas = max_paginas
        self._reputacao: dict[int, dict] = {}

    def coletar(self, produto: Produto) -> list[Oferta]:
        agora = datetime.now(timezone.utc)
        ofertas = []
        for item in self._buscar(produto.busca or produto.nome):
            if item.get("condition") != "new" or not produto.corresponde(item["title"]):
                continue
            loja_oficial = item.get("official_store_id") is not None
            vendedor = item["seller"]["id"]
            if not vendedor_confiavel(self._usuario(vendedor), loja_oficial):
                continue
            ofertas.append(Oferta(
                produto_id=produto.id, loja=LOJA, titulo=item["title"],
                url=item["permalink"], preco=_dec(item["price"]),
                preco_de=_dec(item.get("original_price")),
                frete_gratis=(item.get("shipping") or {}).get("free_shipping"),
                coletado_em=agora,
            ))
        return ofertas

    def _buscar(self, termo: str):
        for pagina in range(self.max_paginas):
            corpo = self._get("/sites/MLB/search", {
                "q": termo, "condition": "new",
                "limit": POR_PAGINA, "offset": pagina * POR_PAGINA,
            })
            yield from corpo.get("results", [])
            total = (corpo.get("paging") or {}).get("total", 0)
            if (pagina + 1) * POR_PAGINA >= total:
                return

    def _usuario(self, vendedor_id: int) -> dict:
        if vendedor_id not in self._reputacao:
            try:
                self._reputacao[vendedor_id] = self._get(f"/users/{vendedor_id}")
            except ErroColeta:
                self._reputacao[vendedor_id] = {}   # sem reputação => não confiável
        return self._reputacao[vendedor_id]

    def _get(self, caminho: str, params: dict | None = None) -> dict:
        for tentativa in range(2):
            token = self.auth.access_token(forcar_renovacao=tentativa > 0)
            resp = self.http.get(f"{API}{caminho}", params=params,
                                 headers={"Authorization": f"Bearer {token}"})
            if resp.status_code != 401:
                break
        if resp.status_code == 403:
            raise ErroColeta(LOJA, f"acesso negado pela API em {caminho} (HTTP 403)")
        if resp.status_code != 200:
            raise ErroColeta(LOJA, f"HTTP {resp.status_code} em {caminho}")
        return resp.json()
