from datetime import datetime, timezone
from decimal import Decimal

from monitor.coletores.base import ErroColeta
from monitor.mensagem import brl, texto_alerta, texto_estou_vivo, texto_falha
from monitor.models import Cupom, Oferta, Produto
from monitor.regras import Alerta

D = Decimal
PRODUTO = Produto(id="r", nome="Raquete Heroes Pro 2026", preco_alvo=D("500"), obrigatorio=["heroes"])


def alerta(era=D("699.90"), minimo=None, caiu_mais=False, **kw):
    base = dict(produto_id="r", loja="Loja de Beach Tennis", titulo="t", url="https://loja/p",
                preco=D("549.90"), coletado_em=datetime(2026, 12, 3, tzinfo=timezone.utc))
    return Alerta(PRODUTO, Oferta(**(base | kw)), era, minimo, caiu_mais)


def test_brl():
    assert brl(D("1299.9")) == "R$ 1.299,90"
    assert brl(D("500")) == "R$ 500,00"


def test_alerta_completo():
    txt = texto_alerta(alerta(
        minimo=D("539.90"), preco_pix=D("522.40"), frete_gratis=True,
        cupom=Cupom(codigo="BT10", preco_final=D("494.91"), fonte="Pelando")))
    assert "Raquete Heroes Pro 2026" in txt
    assert "Loja de Beach Tennis" in txt
    assert "Era R$ 699,90 → agora R$ 549,90 (-21,4%)" in txt
    assert "No Pix: R$ 522,40 (-25,4%)" in txt
    assert "Com cupom BT10: R$ 494,91 (-29,3%)" in txt
    assert "Pelando" in txt
    assert "Menor preço em 30 dias: R$ 539,90" in txt
    assert "Frete grátis" in txt
    assert "Seu alvo: R$ 500,00" in txt
    assert txt.rstrip().endswith("https://loja/p")


def test_alerta_simples_sem_referencia_nem_frete():
    txt = texto_alerta(alerta(era=None, preco=D("480")))
    assert "Preço: R$ 480,00" in txt and "Era" not in txt
    assert "Frete: confira na loja" in txt
    assert "Pix" not in txt and "cupom" not in txt


def test_desconto_so_no_pix_nao_mostra_era_igual_a_agora():
    # caso real: era == preço normal, só o Pix está abaixo do alvo
    txt = texto_alerta(alerta(era=D("549.90"), preco_pix=D("494.91")))
    assert "Era" not in txt and "Preço: R$ 549,90" in txt
    assert "No Pix: R$ 494,91 (-10,0%)" in txt


def test_cupom_de_agregador_avisa_que_pode_nao_valer():
    txt = texto_alerta(alerta(cupom=Cupom(codigo="NS15", preco_final=D("467.42"), fonte="Promobit",
                                          observacao="produtos selecionados", conta_para_alvo=False)))
    assert "Com cupom NS15: R$ 467,42" in txt
    assert "produtos selecionados; pode não valer para este produto" in txt


def test_cupom_com_desconto_deduzido_do_codigo_avisa():
    txt = texto_alerta(alerta(cupom=Cupom(codigo="BEMVINDO10", preco_final=D("494.91"), fonte="página da loja",
                                          observacao="primeira compra", estimado=True)))
    assert "Com cupom BEMVINDO10: R$ 494,91" in txt and "desconto provável" in txt
    assert "primeira compra; o site não informa o desconto; confira no carrinho" in txt


def test_cupom_sem_valor_conhecido():
    txt = texto_alerta(alerta(cupom=Cupom(codigo="SURPRESA", fonte="página da loja")))
    assert "Cupom SURPRESA disponível (desconto não informado)" in txt


def test_alerta_de_queda_adicional():
    assert "caiu ainda mais" in texto_alerta(alerta(caiu_mais=True)).lower()


def test_falha_e_estou_vivo():
    assert "Loja X" in texto_falha(ErroColeta("Loja X", "a loja bloqueou o acesso automático"))
    txt = texto_estou_vivo([PRODUTO], n_lojas=4)
    assert "1 produto" in txt and "4 loja" in txt
