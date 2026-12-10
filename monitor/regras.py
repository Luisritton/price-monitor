"""Quando avisar: preço-alvo, anti-repetição, avisos de falha e o "estou vivo" semanal."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from monitor.coletores.base import ErroColeta
from monitor.estado import Estado, EstadoOferta, hoje
from monitor.models import Oferta, Produto

QUEDA_MINIMA_REALERTA = Decimal("0.99")   # re-alerta se cair pelo menos 1% abaixo do último alerta
INTERVALO_ESTOU_VIVO = timedelta(days=7)


@dataclass
class Alerta:
    produto: Produto
    oferta: Oferta
    era: Decimal | None          # referência do "era X": preço "de" da loja, preço anterior ou preço sem Pix/cupom
    minimo_30_dias: Decimal | None
    caiu_mais: bool              # True = já tinha avisado, mas caiu ainda mais


def _referencia(oferta: Oferta, anterior: Decimal | None) -> Decimal | None:
    agora = oferta.melhor_preco
    for candidato in (oferta.preco_de, anterior, oferta.preco):
        if candidato is not None and candidato > agora:
            return candidato
    return None


def avaliar(produto: Produto, oferta: Oferta, st: EstadoOferta, agora: datetime) -> Alerta | None:
    """Decide se esta oferta gera alerta e atualiza o estado dela."""
    preco = oferta.melhor_preco
    minimo = st.minimo_30_dias(agora, excluir_hoje=False)
    alerta = None

    if preco <= produto.preco_alvo:
        primeira_vez = not st.em_alerta
        caiu_mais = (st.em_alerta and st.preco_ultimo_alerta is not None
                     and preco <= st.preco_ultimo_alerta * QUEDA_MINIMA_REALERTA)
        if primeira_vez or caiu_mais:
            alerta = Alerta(produto, oferta, _referencia(oferta, st.ultimo_preco), minimo, caiu_mais)
            st.em_alerta = True
            st.preco_ultimo_alerta = preco
    else:
        # subiu acima do alvo: a próxima vez que cair abaixo será um alerta novo
        st.em_alerta = False
        st.preco_ultimo_alerta = None

    st.registrar(preco, agora)
    return alerta


def falhas_a_avisar(erros: list[ErroColeta], estado: Estado, agora: datetime) -> list[ErroColeta]:
    """No máximo um aviso de falha por loja por dia."""
    dia = hoje(agora).isoformat()
    avisar = {}
    for erro in erros:
        if estado.ultima_falha_avisada.get(erro.loja) != dia and erro.loja not in avisar:
            avisar[erro.loja] = erro
    for loja in avisar:
        estado.ultima_falha_avisada[loja] = dia
    return list(avisar.values())


def precisa_estou_vivo(estado: Estado, agora: datetime) -> bool:
    ultimo = estado.ultimo_estou_vivo
    if ultimo and agora - datetime.fromisoformat(ultimo) < INTERVALO_ESTOU_VIVO:
        return False
    estado.ultimo_estou_vivo = agora.isoformat()
    return True
