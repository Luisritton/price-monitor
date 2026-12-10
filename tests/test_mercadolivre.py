import json
from decimal import Decimal

import httpx
import pytest
import respx

from monitor.coletores.base import ErroColeta
from monitor.coletores.mercadolivre import (
    API, ArquivoToken, AutenticacaoML, ColetorMercadoLivre, vendedor_confiavel,
)
from monitor.models import Produto

PRODUTO = Produto(id="heroes", nome="Raquete Heroes Pro 2026", preco_alvo=Decimal("500"),
                  obrigatorio=["heroes", "pro", "2026"], proibido=["capa"])


def item(id, titulo, preco, vendedor=1, condition="new", original=None, loja_oficial=None,
         frete=True):
    return {"id": id, "title": titulo, "price": preco, "original_price": original,
            "condition": condition, "permalink": f"https://produto.mercadolivre.com.br/{id}",
            "official_store_id": loja_oficial, "seller": {"id": vendedor},
            "shipping": {"free_shipping": frete}}


def usuario(level="5_green", power="platinum", vendas=1000):
    return {"seller_reputation": {"level_id": level, "power_seller_status": power,
                                  "transactions": {"completed": vendas}}}


@pytest.fixture
def auth(tmp_path):
    arq = ArquivoToken(tmp_path / "token.json")
    arq.salvar({"access_token": "TOKEN", "refresh_token": "R1", "expira_em": 9e12})
    return AutenticacaoML("cid", "secret", arq)


def busca(results, total=None):
    return httpx.Response(200, json={"results": results,
                                     "paging": {"total": total or len(results)}})


class TestVendedorConfiavel:
    def test_loja_oficial_sempre_confiavel(self):
        assert vendedor_confiavel(usuario(level="3_yellow", power=None, vendas=0), loja_oficial=True)

    def test_mercadolider_verde_com_vendas(self):
        assert vendedor_confiavel(usuario(), loja_oficial=False)

    @pytest.mark.parametrize("u", [
        usuario(level="4_light_green"),     # não é verde escuro
        usuario(power=None),                # não é MercadoLíder
        usuario(vendas=49),                 # poucas vendas
        {},                                 # sem reputação
    ])
    def test_rejeita(self, u):
        assert not vendedor_confiavel(u, loja_oficial=False)


@respx.mock
def test_coleta_filtra_titulo_condicao_e_vendedor(auth):
    respx.get(f"{API}/sites/MLB/search").mock(return_value=busca([
        item("MLB1", "Raquete Heroes Pro 2026 Azul", 549.9, vendedor=1, original=699.0),
        item("MLB2", "Raquete Heroes Pro 2025", 400, vendedor=1),               # ano errado
        item("MLB3", "Capa Raquete Heroes Pro 2026", 50, vendedor=1),           # proibido
        item("MLB4", "Raquete Heroes Pro 2026", 450, vendedor=1, condition="used"),
        item("MLB5", "Raquete Heroes Pro 2026", 430, vendedor=2),               # vendedor ruim
        item("MLB6", "Raquete Heroes Pro 2026", 520, vendedor=3, loja_oficial=77, frete=False),
    ]))
    respx.get(f"{API}/users/1").mock(return_value=httpx.Response(200, json=usuario()))
    respx.get(f"{API}/users/2").mock(return_value=httpx.Response(200, json=usuario(vendas=3)))
    respx.get(f"{API}/users/3").mock(return_value=httpx.Response(200, json=usuario(level=None)))

    ofertas = ColetorMercadoLivre(auth).coletar(PRODUTO)

    assert [o.url.rsplit("/", 1)[1] for o in ofertas] == ["MLB1", "MLB6"]
    o = ofertas[0]
    assert o.preco == Decimal("549.9") and o.preco_de == Decimal("699.0")
    assert o.loja == "Mercado Livre" and o.frete_gratis is True
    assert ofertas[1].frete_gratis is False


@respx.mock
def test_busca_usa_token_filtro_de_novo_e_termo(auth):
    rota = respx.get(f"{API}/sites/MLB/search").mock(return_value=busca([]))
    ColetorMercadoLivre(auth).coletar(PRODUTO)
    req = rota.calls.last.request
    assert req.headers["Authorization"] == "Bearer TOKEN"
    assert req.url.params["q"] == "Raquete Heroes Pro 2026"
    assert req.url.params["condition"] == "new"


@respx.mock
def test_reputacao_de_cada_vendedor_e_consultada_uma_vez(auth):
    respx.get(f"{API}/sites/MLB/search").mock(return_value=busca([
        item("MLB1", "Raquete Heroes Pro 2026", 500, vendedor=1),
        item("MLB2", "Raquete Heroes Pro 2026 Preta", 510, vendedor=1),
    ]))
    u = respx.get(f"{API}/users/1").mock(return_value=httpx.Response(200, json=usuario()))
    assert len(ColetorMercadoLivre(auth).coletar(PRODUTO)) == 2
    assert u.call_count == 1


@respx.mock
def test_pagina_ate_o_limite(auth):
    rota = respx.get(f"{API}/sites/MLB/search").mock(return_value=busca([], total=500))
    ColetorMercadoLivre(auth, max_paginas=3).coletar(PRODUTO)
    assert [c.request.url.params["offset"] for c in rota.calls] == ["0", "50", "100"]


@respx.mock
def test_busca_bloqueada_vira_erro_de_coleta_claro(auth):
    respx.get(f"{API}/sites/MLB/search").mock(
        return_value=httpx.Response(403, json={"message": "forbidden"}))
    with pytest.raises(ErroColeta, match="Mercado Livre"):
        ColetorMercadoLivre(auth).coletar(PRODUTO)


class TestAutenticacao:
    @respx.mock
    def test_renova_token_vencido_e_guarda_novo_refresh(self, tmp_path):
        arq = ArquivoToken(tmp_path / "token.json")
        arq.salvar({"access_token": "VELHO", "refresh_token": "R1", "expira_em": 0})
        rota = respx.post(f"{API}/oauth/token").mock(return_value=httpx.Response(200, json={
            "access_token": "NOVO", "refresh_token": "R2", "expires_in": 21600}))

        assert AutenticacaoML("cid", "secret", arq).access_token() == "NOVO"

        enviado = dict(httpx.QueryParams(rota.calls.last.request.content.decode()))
        assert enviado == {"grant_type": "refresh_token", "client_id": "cid",
                           "client_secret": "secret", "refresh_token": "R1"}
        salvo = json.loads((tmp_path / "token.json").read_text())
        assert salvo["refresh_token"] == "R2"   # refresh do ML é de uso único

    @respx.mock
    def test_401_na_busca_forca_renovacao_e_tenta_de_novo(self, auth):
        respx.post(f"{API}/oauth/token").mock(return_value=httpx.Response(200, json={
            "access_token": "NOVO", "refresh_token": "R2", "expires_in": 21600}))
        rota = respx.get(f"{API}/sites/MLB/search").mock(
            side_effect=[httpx.Response(401), busca([])])
        ColetorMercadoLivre(auth).coletar(PRODUTO)
        assert rota.calls.last.request.headers["Authorization"] == "Bearer NOVO"

    @respx.mock
    def test_refresh_recusado_explica_o_que_fazer(self, tmp_path):
        arq = ArquivoToken(tmp_path / "token.json")
        arq.salvar({"access_token": "X", "refresh_token": "R1", "expira_em": 0})
        respx.post(f"{API}/oauth/token").mock(
            return_value=httpx.Response(400, json={"error": "invalid_grant"}))
        with pytest.raises(ErroColeta, match="autoriza"):
            AutenticacaoML("cid", "secret", arq).access_token()
