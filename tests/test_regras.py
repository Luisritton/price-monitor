from datetime import datetime, timedelta, timezone
from decimal import Decimal

from monitor.coletores.base import ErroColeta
from monitor.estado import Estado, EstadoOferta
from monitor.models import Cupom, Oferta, Produto
from monitor.regras import avaliar, falhas_a_avisar, precisa_estou_vivo

D = Decimal
T0 = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
PRODUTO = Produto(id="r", nome="Raquete", preco_alvo=D("500"), obrigatorio=["raquete"])


def oferta(preco, **kw):
    return Oferta(produto_id="r", loja="Loja", titulo="Raquete", url="https://x",
                  preco=D(str(preco)), coletado_em=T0, **kw)


def rodar(st, *precos, inicio=T0):
    """Avalia uma sequência de preços, uma execução por hora; devolve os alertas (ou None)."""
    return [avaliar(PRODUTO, oferta(p), st, inicio + timedelta(hours=i)) for i, p in enumerate(precos)]


class TestAntiRepeticao:
    def test_acima_do_alvo_nao_alerta(self):
        assert rodar(EstadoOferta(), 600, 510) == [None, None]

    def test_alvo_exato_alerta(self):
        assert rodar(EstadoOferta(), 500)[0] is not None

    def test_alerta_uma_vez_enquanto_continua_abaixo(self):
        alertas = rodar(EstadoOferta(), 600, 490, 490, 495)
        assert [a is not None for a in alertas] == [False, True, False, False]

    def test_realerta_se_cair_pelo_menos_1_porcento(self):
        alertas = rodar(EstadoOferta(), 490, 487, 480)
        assert [a is not None for a in alertas] == [True, False, True]
        assert alertas[2].caiu_mais is True

    def test_realerta_se_voltar_abaixo_depois_de_subir(self):
        alertas = rodar(EstadoOferta(), 490, 550, 495)
        assert [a is not None for a in alertas] == [True, False, True]
        assert alertas[2].caiu_mais is False

    def test_pix_ou_cupom_abaixo_do_alvo_disparam(self):
        st = EstadoOferta()
        assert avaliar(PRODUTO, oferta(540, preco_pix=D("499")), st, T0) is not None
        st2 = EstadoOferta()
        com_cupom = oferta(540, cupom=Cupom(codigo="BT10", preco_final=D("486")))
        assert avaliar(PRODUTO, com_cupom, st2, T0) is not None


class TestReferenciaEra:
    def test_usa_preco_de_da_loja(self):
        [a] = [avaliar(PRODUTO, oferta(480, preco_de=D("699")), EstadoOferta(), T0)]
        assert a.era == D("699")

    def test_sem_preco_de_usa_preco_anterior(self):
        a = rodar(EstadoOferta(), 600, 480)[1]
        assert a.era == D("600")

    def test_so_pix_abaixo_usa_preco_normal(self):
        a = avaliar(PRODUTO, oferta(540, preco_pix=D("499")), EstadoOferta(), T0)
        assert a.era == D("540")

    def test_sem_referencia(self):
        assert avaliar(PRODUTO, oferta(480), EstadoOferta(), T0).era is None


class TestHistorico:
    def test_minimo_30_dias_mostrado_no_alerta(self):
        st = EstadoOferta()
        avaliar(PRODUTO, oferta(530), st, T0 - timedelta(days=10))
        avaliar(PRODUTO, oferta(560), st, T0 - timedelta(days=2))
        assert avaliar(PRODUTO, oferta(490), st, T0).minimo_30_dias == D("530")

    def test_historico_esquece_depois_de_30_dias(self):
        st = EstadoOferta()
        avaliar(PRODUTO, oferta(450), st, T0 - timedelta(days=31))
        avaliar(PRODUTO, oferta(600), st, T0)
        assert st.minimo_30_dias(T0, excluir_hoje=False) == D("600")

    def test_estado_sobrevive_salvar_e_carregar(self, tmp_path):
        estado = Estado()
        rodar(estado.oferta("r", "https://x"), 600, 490)
        estado.ultima_falha_avisada["Loja"] = "2026-12-03"
        estado.salvar(tmp_path / "e.json")

        lido = Estado.carregar(tmp_path / "e.json")
        st = lido.oferta("r", "https://x")
        assert st.em_alerta and st.preco_ultimo_alerta == D("490") and st.ultimo_preco == D("490")
        assert lido.ultima_falha_avisada == {"Loja": "2026-12-03"}
        # continua sem repetir depois de recarregar
        assert avaliar(PRODUTO, oferta(490), st, T0 + timedelta(hours=5)) is None

    def test_estado_inexistente_comeca_vazio(self, tmp_path):
        assert Estado.carregar(tmp_path / "nao_existe.json").ofertas == {}


class TestSaude:
    def test_falha_avisada_uma_vez_por_dia_por_loja(self):
        estado = Estado()
        erros = [ErroColeta("A", "403"), ErroColeta("A", "403 de novo"), ErroColeta("B", "layout")]
        assert [e.loja for e in falhas_a_avisar(erros, estado, T0)] == ["A", "B"]
        assert falhas_a_avisar(erros, estado, T0 + timedelta(hours=3)) == []
        assert [e.loja for e in falhas_a_avisar(erros, estado, T0 + timedelta(days=1))] == ["A", "B"]

    def test_dia_segue_horario_de_brasilia(self):
        estado = Estado()
        # 02:30 UTC do dia 4 ainda é 23:30 do dia 3 em Brasília
        falhas_a_avisar([ErroColeta("A", "x")], estado, datetime(2026, 12, 3, 12, tzinfo=timezone.utc))
        assert falhas_a_avisar([ErroColeta("A", "x")], estado,
                               datetime(2026, 12, 4, 2, 30, tzinfo=timezone.utc)) == []

    def test_estou_vivo_semanal(self):
        estado = Estado()
        assert precisa_estou_vivo(estado, T0) is True
        assert precisa_estou_vivo(estado, T0 + timedelta(days=6)) is False
        assert precisa_estou_vivo(estado, T0 + timedelta(days=7)) is True
