"""Uma rodada do monitor: coleta tudo, aplica as regras e devolve as mensagens a enviar."""
from __future__ import annotations

from datetime import datetime

from monitor.coletores.base import ErroColeta
from monitor.coletores.lojas import ColetorLojas
from monitor.coletores.mercadolivre import ColetorMercadoLivre
from monitor.estado import Estado
from monitor.mensagem import texto_alerta, texto_estou_vivo, texto_falha
from monitor.models import Oferta, Produto
from monitor.regras import avaliar, falhas_a_avisar, precisa_estou_vivo


def executar(produtos: list[Produto], estado: Estado, agora: datetime,
             lojas: ColetorLojas | None = None,
             ml: ColetorMercadoLivre | None = None,
             com_estou_vivo: bool = True) -> list[str]:
    mensagens: list[str] = []
    erros: list[ErroColeta] = []

    for produto in produtos:
        ofertas: list[Oferta] = []
        if ml is not None:
            try:
                ofertas += ml.coletar(produto)
            except ErroColeta as e:
                erros.append(e)
        if lojas is not None:
            achadas, falhas = lojas.coletar(produto)
            ofertas += achadas
            erros += falhas

        for oferta in ofertas:
            alerta = avaliar(produto, oferta, estado.oferta(produto.id, oferta.url), agora)
            if alerta:
                mensagens.append(texto_alerta(alerta))

    mensagens += [texto_falha(e) for e in falhas_a_avisar(erros, estado, agora)]

    if com_estou_vivo and produtos and precisa_estou_vivo(estado, agora):
        n_lojas = sum(len(p.lojas) for p in produtos) + (1 if ml is not None else 0)
        mensagens.append(texto_estou_vivo(produtos, n_lojas))
    return mensagens
