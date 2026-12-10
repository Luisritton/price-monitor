from datetime import datetime, timedelta, timezone
from decimal import Decimal

from monitor.coletores.base import ErroColeta
from monitor.estado import Estado
from monitor.execucao import executar
from monitor.models import Oferta, PaginaLoja, Produto

T0 = datetime(2026, 12, 3, 15, tzinfo=timezone.utc)
PRODUTO = Produto(id="r", nome="Raquete Heroes Pro 2026", preco_alvo=Decimal("500"),
                  obrigatorio=["heroes"], lojas=[PaginaLoja(loja="Loja A", url="https://a/p")])


class LojasFalsas:
    def __init__(self, precos, erros=()):
        self.precos = list(precos)
        self.erros = list(erros)

    def coletar(self, produto):
        preco = self.precos.pop(0)
        ofertas = [Oferta(produto_id=produto.id, loja="Loja A", titulo=produto.nome,
                          url="https://a/p", preco=Decimal(preco), coletado_em=T0)]
        return ofertas, self.erros


class MLQueFalha:
    def coletar(self, produto):
        raise ErroColeta("Mercado Livre", "acesso negado")


def test_rodadas_seguidas_alertam_uma_vez_e_estou_vivo_semanal():
    estado = Estado()
    lojas = LojasFalsas(["520", "480", "480"])
    r1 = executar([PRODUTO], estado, T0, lojas=lojas)
    r2 = executar([PRODUTO], estado, T0 + timedelta(hours=1), lojas=lojas)
    r3 = executar([PRODUTO], estado, T0 + timedelta(hours=2), lojas=lojas)

    assert len(r1) == 1 and "funcionando" in r1[0]          # só o "estou vivo"
    assert len(r2) == 1 and "Abaixo do seu alvo" in r2[0]
    assert r3 == []


def test_falha_de_uma_fonte_nao_impede_as_outras():
    estado = Estado()
    msgs = executar([PRODUTO], estado, T0, lojas=LojasFalsas(["450"]), ml=MLQueFalha())
    assert any("Abaixo do seu alvo" in m for m in msgs)
    assert any("Mercado Livre" in m and "Parei" in m for m in msgs)


def test_sem_produtos_nao_manda_nada():
    assert executar([], Estado(), T0, lojas=LojasFalsas([])) == []
