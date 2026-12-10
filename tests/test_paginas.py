from decimal import Decimal

from monitor.coletores.paginas import dinheiro, extrair

D = Decimal


def pagina(head="", body=""):
    return f"<html><head>{head}</head><body>{body}</body></html>"


def ld(json_txt):
    return f'<script type="application/ld+json">{json_txt}</script>'


class TestDinheiro:
    def test_formatos_brasileiros(self):
        assert dinheiro("R$ 1.299,90") == D("1299.90")
        assert dinheiro("R$499,9") == D("499.9")
        assert dinheiro("R$ 500") == D("500")

    def test_invalido(self):
        assert dinheiro("grátis") is None


class TestJsonLd:
    def test_produto_com_oferta_simples(self):
        d = extrair(pagina(ld('''{"@context":"https://schema.org","@type":"Product",
            "name":"Raquete Heroes Pro 2026",
            "offers":{"@type":"Offer","price":"549.90","priceCurrency":"BRL",
                      "availability":"https://schema.org/InStock"}}''')))
        assert d.titulo == "Raquete Heroes Pro 2026"
        assert d.preco == D("549.90")
        assert d.disponivel is True

    def test_graph_lista_de_ofertas_e_esgotado(self):
        d = extrair(pagina(ld('''{"@graph":[{"@type":"WebSite"},
            {"@type":["Product"],"name":"R","offers":[
              {"@type":"Offer","price":600,"availability":"http://schema.org/OutOfStock"},
              {"@type":"Offer","price":580,"availability":"http://schema.org/OutOfStock"}]}]}''')))
        assert d.preco == D("580")
        assert d.disponivel is False

    def test_preco_dentro_de_price_specification(self):
        # caso real (loja WooCommerce)
        d = extrair(pagina(ld('''{"@type":"Product","name":"R","offers":[{"@type":"Offer",
            "priceSpecification":[{"@type":"UnitPriceSpecification","price":"2599.90","priceCurrency":"BRL"}],
            "availability":"https://schema.org/InStock"}]}''')))
        assert d.preco == D("2599.90") and d.disponivel is True

    def test_pix_pelo_percentual_no_topo_do_site(self):
        # caso real: faixa "10% de Desconto PIX" no cabeçalho, longe do preço
        d = extrair(pagina(ld('{"@type":"Product","name":"R","offers":{"price":"2599.90"}}'),
                           "<div>10% de Desconto PIX</div>" + "<p>x</p>" * 200 +
                           "<p>R$ 2.599,90</p><p>R$ 2.339,91 à vista</p>"))
        assert d.preco_pix == D("2339.91")

    def test_banner_de_pix_de_outra_coisa_nao_vale(self):
        # caso real: "MARCA X COM 18% OFF NO PIX EM TODO SITE" no menu
        d = extrair(pagina(ld('{"@type":"Product","name":"R","offers":{"price":"2549.90"}}'),
                           "<div>MARCA X COM 18% OFF NO PIX</div>" + "<p>x</p>" * 200 + "<p>R$ 2.549,90</p>"))
        assert d.preco_pix is None

    def test_aggregate_offer_usa_low_price(self):
        d = extrair(pagina(ld('''{"@type":"Product","name":"R",
            "offers":{"@type":"AggregateOffer","lowPrice":"499.00","highPrice":"520"}}''')))
        assert d.preco == D("499.00")

    def test_json_ld_quebrado_nao_derruba(self):
        d = extrair(pagina(ld("{quebrado") + '<meta property="product:price:amount" content="300.00">'
                           + '<meta property="og:title" content="Raquete X">'))
        assert d.preco == D("300.00") and d.titulo == "Raquete X"


class TestProdutosRelacionados:
    """Caso real (Nuvemshop): JSON-LD de vitrines 'veja também' vem antes do produto da página."""

    RELACIONADO = ld('{"@type":"Product","name":"Raquete Outra 2026",'
                     '"url":"https://loja.com/produtos/outra/","offers":{"price":"2999"}}')

    def test_usa_main_entity_da_webpage(self):
        principal = ld('{"@type":"WebPage","mainEntity":{"@type":"Product","name":"Raquete NG17 2026",'
                       '"offers":{"price":"3199.00"}}}')
        d = extrair(pagina(self.RELACIONADO + principal))
        assert (d.titulo, d.preco) == ("Raquete NG17 2026", D("3199.00"))

    def test_usa_produto_com_a_url_da_pagina(self):
        proprio = ld('{"@type":"Product","name":"Raquete NG17 2026",'
                     '"url":"https://loja.com/produtos/ng17/","offers":{"price":"3199"}}')
        d = extrair(pagina(self.RELACIONADO + proprio), url="https://loja.com/produtos/ng17?x=1")
        assert d.preco == D("3199")

    def test_varios_produtos_sem_saber_qual_nao_confia_no_json_ld(self):
        outro = ld('{"@type":"Product","name":"Raquete Mais Uma","offers":{"price":"100"}}')
        d = extrair(pagina(self.RELACIONADO + outro + '<meta property="og:title" content="Raquete NG17">'
                           '<meta property="nuvemshop:price" content="3199">'))
        assert (d.titulo, d.preco) == ("Raquete NG17", D("3199"))

    def test_main_entity_sem_preco_cai_para_meta_tag(self):
        principal = ld('{"@type":"WebPage","mainEntity":{"@type":"Product","name":"Raquete NG17 2026"}}')
        d = extrair(pagina(self.RELACIONADO + principal + '<meta property="nuvemshop:price" content="3199">'))
        assert (d.titulo, d.preco) == ("Raquete NG17 2026", D("3199"))


class TestOutrasFontes:
    def test_microdata(self):
        d = extrair(pagina(body='<h1 itemprop="name">Raquete Y</h1>'
                                '<span itemprop="price" content="450.00">R$ 450,00</span>'))
        assert d.preco == D("450.00") and d.titulo == "Raquete Y"

    def test_sem_preco(self):
        assert extrair(pagina(body="<h1>Raquete</h1>")).preco is None


PRODUTO_LD = ld('{"@type":"Product","name":"Raquete Heroes Pro 2026",'
                '"offers":{"@type":"Offer","price":"500.00"}}')


class TestPix:
    def test_preco_no_pix_explicito(self):
        d = extrair(pagina(PRODUTO_LD, "<div>R$ 500,00</div><div>R$ 475,00 no Pix</div>"))
        assert d.preco_pix == D("475.00")

    def test_pix_antes_do_valor(self):
        d = extrair(pagina(PRODUTO_LD, "<p>À vista no PIX: <b>R$ 460,00</b></p>"))
        assert d.preco_pix == D("460.00")

    def test_percentual_no_pix_sem_valor(self):
        d = extrair(pagina(PRODUTO_LD, "<p>Ganhe 10% de desconto pagando no Pix</p>"))
        assert d.preco_pix == D("450.00")

    def test_ignora_valor_de_outro_produto_muito_mais_barato(self):
        # carrossel de "veja também": overgrip a R$ 39,90 no pix não é o preço da raquete
        d = extrair(pagina(PRODUTO_LD, "<li>Overgrip R$ 39,90 no Pix</li>"))
        assert d.preco_pix is None

    def test_pix_do_produto_e_nao_da_vitrine_de_relacionados(self):
        # caso real lojadebeachtennis.com.br: a vitrine abaixo tem Pix menor e ainda plausível
        d = extrair(pagina(PRODUTO_LD,
                           "<div>R$ 500,00 R$ 450,00 com Pix em 10x de R$ 50,00</div>"
                           "<ul><li>Raquete Outra R$ 420,00 R$ 399,00 com Pix</li></ul>"))
        assert d.preco_pix == D("450.00")

    def test_centavos_em_elemento_separado(self):
        # caso real sportfan.com.br: "R$ 476 , 91 pagando com PIX"
        d = extrair(pagina(PRODUTO_LD, "<p>R$ 500,00</p><p>R$ <b>476</b> , <sup>91</sup> pagando com PIX</p>"))
        assert d.preco_pix == D("476.91")

    def test_rodape_pague_com_pix_sem_valor(self):
        assert extrair(pagina(PRODUTO_LD, "<footer>Pague com Pix ou cartão</footer>")).preco_pix is None


class TestPrecoDe:
    def test_riscado(self):
        d = extrair(pagina(PRODUTO_LD, "<del>R$ 699,90</del> R$ 500,00"))
        assert d.preco_de == D("699.90")

    def test_classe_old_price(self):
        d = extrair(pagina(PRODUTO_LD, '<span class="price-old">De: R$ 650,00</span>'))
        assert d.preco_de == D("650.00")

    def test_de_por_logo_antes_do_preco_ignora_riscado_de_relacionado(self):
        d = extrair(pagina(PRODUTO_LD, "<p>De: R$ 699,90 Por: R$ 500,00</p>"
                                       "<li><del>R$ 1.599,90</del> R$ 899,90</li>"))
        assert d.preco_de == D("699.90")

    def test_riscado_menor_que_preco_e_ignorado(self):
        assert extrair(pagina(PRODUTO_LD, "<s>R$ 120,00</s>")).preco_de is None


class TestFrete:
    def test_frete_gratis_acima_de_valor_atingido(self):
        d = extrair(pagina(PRODUTO_LD, "<div>Frete grátis acima de R$ 299</div>"))
        assert d.frete_gratis is True

    def test_frete_gratis_acima_de_valor_nao_atingido(self):
        d = extrair(pagina(PRODUTO_LD, "<div>FRETE GRÁTIS para compras acima de R$ 799,00</div>"))
        assert d.frete_gratis is False

    def test_sem_informacao(self):
        assert extrair(pagina(PRODUTO_LD, "<div>Entregamos em todo Brasil</div>")).frete_gratis is None
