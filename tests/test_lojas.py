from decimal import Decimal

import httpx
import pytest
import respx

from monitor.coletores.base import ErroColeta
from monitor.coletores.lojas import ColetorLojas
from monitor.models import PaginaLoja, Produto

URL = "https://lojabt.com.br/raquete-heroes"
URL2 = "https://outra.com.br/heroes"


def produto(*urls):
    return Produto(id="heroes", nome="Raquete Heroes Pro 2026", preco_alvo=Decimal("500"),
                   obrigatorio=["heroes", "pro", "2026"],
                   lojas=[PaginaLoja(loja=f"Loja {i}", url=u) for i, u in enumerate(urls, 1)])


def html(nome="Raquete Heroes Pro 2026", preco="549.90", estoque="InStock", corpo=""):
    return (f'<html><head><script type="application/ld+json">{{"@type":"Product","name":"{nome}",'
            f'"offers":{{"price":"{preco}","availability":"https://schema.org/{estoque}"}}}}'
            f'</script></head><body>{corpo}</body></html>')


@respx.mock
def test_gera_oferta_com_pix_e_preco_de():
    respx.get(URL).mock(return_value=httpx.Response(200, text=html(
        corpo="<del>R$ 699,90</del> <p>R$ 522,40 no Pix</p>")))
    ofertas, erros = ColetorLojas().coletar(produto(URL))
    assert erros == []
    [o] = ofertas
    assert (o.loja, o.url, o.preco) == ("Loja 1", URL, Decimal("549.90"))
    assert o.preco_pix == Decimal("522.40") and o.preco_de == Decimal("699.90")


@respx.mock
def test_cupom_da_pagina_entra_na_oferta_e_conta_para_o_alvo():
    respx.get(URL).mock(return_value=httpx.Response(200, text=html(
        preco="549.90", corpo="<div>Use o cupom BEACH10 e ganhe 10% OFF</div>")))
    [o], _ = ColetorLojas().coletar(produto(URL))
    assert o.cupom.codigo == "BEACH10" and o.cupom.preco_final == Decimal("494.91")
    assert o.melhor_preco == Decimal("494.91")


@respx.mock
def test_cupom_do_promobit_informa_mas_nao_dispara():
    import json
    dados = {"props": {"pageProps": {"serverCoupons": {"coupons": [
        {"couponCode": "PB20", "couponDiscount": "20% OFF", "couponStatusName": "APPROVED"}]}}}}
    respx.get(URL).mock(return_value=httpx.Response(200, text=html(preco="549.90")))
    rota = respx.get("https://www.promobit.com.br/cupons/loja/lojabt/").mock(return_value=httpx.Response(
        200, text=f'<script id="__NEXT_DATA__">{json.dumps(dados)}</script>'))
    p = Produto(id="h", nome="Raquete Heroes Pro 2026", preco_alvo=Decimal("500"),
                obrigatorio=["heroes"], lojas=[PaginaLoja(loja="A", url=URL, promobit="lojabt"),
                                               PaginaLoja(loja="A", url=URL, promobit="lojabt")])
    ofertas, _ = ColetorLojas().coletar(p)
    assert ofertas[0].cupom.codigo == "PB20" and not ofertas[0].cupom.conta_para_alvo
    assert ofertas[0].melhor_preco == Decimal("549.90")
    assert rota.call_count == 1   # Promobit consultado uma vez por rodada


@respx.mock
def test_esgotado_nao_gera_oferta_nem_erro():
    respx.get(URL).mock(return_value=httpx.Response(200, text=html(estoque="OutOfStock")))
    assert ColetorLojas().coletar(produto(URL)) == ([], [])


@respx.mock
@pytest.mark.parametrize("resposta", [
    httpx.Response(403, text="Forbidden"),
    httpx.Response(200, text="<html><title>Just a moment...</title>captcha</html>"),
    httpx.Response(404, text="não encontrado"),
])
def test_bloqueio_ou_pagina_sumida_vira_erro_sem_derrubar_outras_lojas(resposta):
    respx.get(URL).mock(return_value=resposta)
    respx.get(URL2).mock(return_value=httpx.Response(200, text=html(preco="530")))
    ofertas, erros = ColetorLojas().coletar(produto(URL, URL2))
    assert [o.loja for o in ofertas] == ["Loja 2"]
    assert [e.loja for e in erros] == ["Loja 1"]


@respx.mock
def test_pagina_sem_preco_vira_erro_de_layout():
    respx.get(URL).mock(return_value=httpx.Response(200, text="<html><h1>Raquete Heroes Pro 2026</h1></html>"))
    _, [erro] = ColetorLojas().coletar(produto(URL))
    assert "preço" in erro.motivo


@respx.mock
def test_pagina_de_outro_produto_vira_erro():
    # loja redirecionou para outro modelo/ano: não podemos alertar com o preço errado
    respx.get(URL).mock(return_value=httpx.Response(200, text=html(nome="Raquete Heroes Pro 2025")))
    ofertas, [erro] = ColetorLojas().coletar(produto(URL))
    assert ofertas == [] and "não corresponde" in erro.motivo


@respx.mock
def test_falha_de_rede_vira_erro():
    respx.get(URL).mock(side_effect=httpx.ConnectTimeout("timeout"))
    _, [erro] = ColetorLojas().coletar(produto(URL))
    assert erro.loja == "Loja 1"
