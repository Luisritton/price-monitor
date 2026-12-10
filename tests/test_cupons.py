from datetime import datetime, timezone
from decimal import Decimal

import httpx
import respx

from monitor.cupons import RegraCupom, aplicar, da_pagina, interpretar, melhor_cupom, promobit

D = Decimal
AGORA = datetime(2026, 12, 3, 15, tzinfo=timezone.utc)


class TestInterpretar:
    def test_percentual(self):
        r = interpretar("BT10", "10% OFF em todo o site", fonte="x")
        assert r.percentual == D("10") and r.valor_fixo is None

    def test_valor_fixo_minimo_e_teto(self):
        r = interpretar("C50", "R$ 50 OFF em compras acima de R$ 400. Desconto máximo de R$ 50", fonte="x")
        assert (r.valor_fixo, r.minimo) == (D("50"), D("400"))
        r2 = interpretar("C15", "15% OFF. Compras acima de R$1.000,00 o desconto máximo será de R$150.", fonte="x")
        assert (r2.percentual, r2.maximo_desconto) == (D("15"), D("150"))
        assert r2.minimo is None   # caso real Promobit: "acima de R$1.000 o desconto máximo" não é mínimo

    def test_observacoes_relevantes(self):
        r = interpretar("NOVO", "5% na primeira compra pelo app em produtos selecionados", fonte="x")
        assert "primeira compra" in r.observacao and "app" in r.observacao and "selecionados" in r.observacao


class TestAplicar:
    def test_percentual(self):
        c = aplicar(RegraCupom("BT10", fonte="loja", percentual=D("10")), D("549.90"))
        assert c.codigo == "BT10" and c.preco_final == D("494.91")

    def test_minimo_nao_atingido(self):
        assert aplicar(RegraCupom("C", fonte="x", valor_fixo=D("50"), minimo=D("600")), D("549.90")) is None

    def test_teto_de_desconto(self):
        c = aplicar(RegraCupom("C", fonte="x", percentual=D("15"), maximo_desconto=D("150")), D("2000"))
        assert c.preco_final == D("1850")

    def test_sem_valor_conhecido_mostra_codigo_sem_preco(self):
        c = aplicar(RegraCupom("SURPRESA", fonte="x"), D("500"))
        assert c.codigo == "SURPRESA" and c.preco_final is None

    def test_so_cupom_da_propria_loja_conta_para_o_alvo(self):
        assert aplicar(RegraCupom("A", fonte="página da loja", percentual=D("10"),
                                  da_loja=True), D("500")).conta_para_alvo
        assert not aplicar(RegraCupom("B", fonte="Promobit", percentual=D("10")), D("500")).conta_para_alvo

    def test_melhor_cupom_prefere_o_que_conta_e_o_mais_barato(self):
        regras = [RegraCupom("AGREG", fonte="Promobit", percentual=D("20")),
                  RegraCupom("LOJA5", fonte="loja", percentual=D("5"), da_loja=True),
                  RegraCupom("LOJA10", fonte="loja", percentual=D("10"), da_loja=True)]
        assert melhor_cupom(regras, D("500")).codigo == "LOJA10"


class TestQuandoCupomDeAgregadorConta:
    """Meio-termo: agregador só dispara alerta se valer para a loja toda, sem restrição de produto."""

    def conta(self, texto):
        return aplicar(interpretar("X", texto, fonte="Promobit"), D("500")).conta_para_alvo

    def test_loja_toda_conta(self):
        assert self.conta("10% OFF em todo o site")
        assert self.conta("R$ 50 de desconto em toda a loja acima de R$ 300")

    def test_primeira_compra_conta_e_fica_na_observacao(self):
        c = aplicar(interpretar("BEMVINDO", "10% OFF em todo o site na primeira compra",
                                fonte="Promobit"), D("500"))
        assert c.conta_para_alvo and c.observacao == "primeira compra"

    def test_app_e_nao_acumulativo_nao_impedem(self):
        assert self.conta("5% em todo o site comprando pelo app. Não acumulativo.")

    def test_validade_com_ate_nao_e_restricao(self):
        assert self.conta("10% OFF em todo o site, válido até 31/12")

    def test_restricoes_nao_contam(self):
        assert not self.conta("15% OFF em produtos selecionados")
        assert not self.conta("Até 20% OFF em todo o site")
        assert not self.conta("10% em todo o site, exceto lançamentos")
        assert not self.conta("10% OFF na categoria raquetes de toda a loja")

    def test_sem_dizer_que_vale_para_tudo_nao_conta(self):
        assert not self.conta("10% OFF")


class TestDaPagina:
    def test_acha_codigo_e_desconto_no_banner(self):
        [r] = da_pagina("Frete grátis | Use o cupom BEACH10 e ganhe 10% de desconto | Parcele em 10x")
        assert (r.codigo, r.percentual, r.da_loja) == ("BEACH10", D("10"), True)

    def test_varios_formatos(self):
        codigos = {r.codigo for r in da_pagina(
            'Cupom: "NATAL15" 15% OFF ... cupom de desconto PRIMEIRA5 5% na primeira compra')}
        assert codigos == {"NATAL15", "PRIMEIRA5"}

    def test_desconto_deduzido_do_numero_no_codigo(self):
        # caso real (Drop Sul): banner sem o percentual
        [r] = da_pagina("Primeira compra utilize o cupom BEMVINDO10")
        assert (r.percentual, r.estimado, r.da_loja) == (D("10"), True, True)
        c = aplicar(r, D("2474.91"))
        assert c.preco_final == D("2227.42") and c.estimado and c.conta_para_alvo
        assert c.observacao == "primeira compra"

    def test_desconto_escrito_na_pagina_vence_o_do_codigo(self):
        [r] = da_pagina("Use o cupom BEMVINDO10 e ganhe 15% OFF")
        assert (r.percentual, r.estimado) == (D("15"), False)

    def test_numero_que_nao_parece_percentual_nao_vira_desconto(self):
        [r] = da_pagina("Use o cupom BEACH2026")      # ano, não percentual
        assert r.percentual is None and not r.estimado
        [r] = da_pagina("Use o cupom BT10")           # prefixo curto demais para confiar
        assert r.percentual is None

    def test_ignora_palavras_que_nao_sao_codigo(self):
        assert da_pagina("Aplicar CUPOM DE DESCONTO no carrinho. Cupom inválido.") == []


@respx.mock
def test_promobit_le_cupons_validos_da_loja():
    proximo = {"props": {"pageProps": {"serverCoupons": {"coupons": [
        {"couponCode": "BT10", "couponDiscount": "10% OFF", "couponInstructions": "Em todo o site",
         "couponStatusName": "APPROVED", "couponUntil": None},
        {"couponCode": "VELHO", "couponDiscount": "20% OFF", "couponInstructions": "",
         "couponStatusName": "APPROVED", "couponUntil": "2026-11-01T00:00:00-0300"},
        {"couponCode": None, "couponDiscount": "5% OFF", "couponInstructions": "link de oferta",
         "couponStatusName": "APPROVED", "couponUntil": None},
    ]}}}}
    import json
    html = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(proximo)}</script>'
    respx.get("https://www.promobit.com.br/cupons/loja/lojabt/").mock(
        return_value=httpx.Response(200, text=html))
    [r] = promobit("lojabt", httpx.Client(), AGORA)
    assert (r.codigo, r.percentual, r.fonte, r.da_loja) == ("BT10", D("10"), "Promobit", False)


@respx.mock
def test_promobit_fora_do_ar_nao_quebra():
    respx.get("https://www.promobit.com.br/cupons/loja/lojabt/").mock(return_value=httpx.Response(500))
    assert promobit("lojabt", httpx.Client(), AGORA) == []
