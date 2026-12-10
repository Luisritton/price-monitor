from datetime import datetime
from decimal import Decimal

from monitor.models import Cupom, Oferta, Produto


def produto(**kw):
    base = dict(id="r", nome="Raquete Heroes Pro 2026", preco_alvo=Decimal("500"),
                obrigatorio=["heroes", "pro", "2026"], proibido=["usado", "capa"])
    return Produto(**(base | kw))


def oferta(**kw):
    base = dict(produto_id="r", loja="Loja", titulo="Raquete Heroes Pro 2026",
                url="https://x", preco=Decimal("600"), coletado_em=datetime(2026, 12, 3))
    return Oferta(**(base | kw))


class TestCorrespondencia:
    def test_titulo_com_todas_as_palavras_bate(self):
        assert produto().corresponde("RAQUETE BEACH TENNIS HEROES PRO 2026 - AZUL")

    def test_ignora_acentos_e_caixa(self):
        p = produto(obrigatorio=["raquete", "pró"])
        assert p.corresponde("Raquete Pro")
        assert produto(obrigatorio=["raquete"]).corresponde("RAQUÊTE")

    def test_ano_diferente_nao_bate(self):
        assert not produto().corresponde("Raquete Heroes Pro 2025")

    def test_palavra_proibida_descarta(self):
        assert not produto().corresponde("Capa para Raquete Heroes Pro 2026")
        assert not produto().corresponde("Raquete Heroes Pro 2026 usado")

    def test_palavra_inteira_nao_parcial(self):
        # "pro" não pode casar dentro de "proteção"; "capa" não dentro de "capacidade"
        p = produto(obrigatorio=["heroes", "pro"])
        assert not p.corresponde("Heroes proteção")
        assert produto(proibido=["capa"]).corresponde("Raquete Heroes Pro 2026 capacidade")


class TestMelhorPreco:
    def test_sem_pix_nem_cupom_e_o_preco_normal(self):
        assert oferta().melhor_preco == Decimal("600")

    def test_pix_mais_barato_ganha(self):
        assert oferta(preco_pix=Decimal("570")).melhor_preco == Decimal("570")

    def test_cupom_mais_barato_ganha(self):
        o = oferta(preco_pix=Decimal("570"),
                   cupom=Cupom(codigo="BT10", preco_final=Decimal("540")))
        assert o.melhor_preco == Decimal("540")

    def test_desconto_percentual_sobre_preco_de_referencia(self):
        assert oferta(preco=Decimal("450")).desconto_sobre(Decimal("600")) == Decimal("25.0")
