"""Texto das mensagens (o envio pelo Telegram fica em monitor/notificar)."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from monitor.coletores.base import ErroColeta
from monitor.models import Produto
from monitor.regras import Alerta


def brl(valor: Decimal) -> str:
    inteiro = f"{valor.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}"
    return "R$ " + inteiro.replace(",", "_").replace(".", ",").replace("_", ".")


def _pct(preco: Decimal, referencia: Decimal | None) -> str:
    if not referencia or preco >= referencia:
        return ""
    pct = ((referencia - preco) / referencia * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f" (-{str(pct).replace('.', ',')}%)"


def texto_alerta(a: Alerta) -> str:
    o = a.oferta
    titulo = "📉 Caiu ainda mais!" if a.caiu_mais else "🔔 Abaixo do seu alvo!"
    linhas = [titulo, f"*{a.produto.nome}*", f"🏪 {o.loja}"]

    if a.era and a.era > o.preco:
        linhas.append(f"💰 Era {brl(a.era)} → agora {brl(o.preco)}{_pct(o.preco, a.era)}")
    else:   # sem referência, ou o desconto é só no Pix/cupom
        linhas.append(f"💰 Preço: {brl(o.preco)}")
    if o.preco_pix is not None and o.preco_pix < o.preco:
        linhas.append(f"⚡ No Pix: {brl(o.preco_pix)}{_pct(o.preco_pix, a.era or o.preco)}")
    if o.cupom:
        c = o.cupom
        fonte = f" (via {c.fonte})" if c.fonte else ""
        if c.preco_final is not None:
            provavel = " (desconto provável)" if c.estimado else ""
            linhas.append(f"🎟️ Com cupom {c.codigo}: {brl(c.preco_final)}"
                          f"{_pct(c.preco_final, a.era or o.preco)}{provavel}{fonte}")
        else:
            linhas.append(f"🎟️ Cupom {c.codigo} disponível (desconto não informado){fonte}")
        avisos = [c.observacao] if c.observacao else []
        if c.estimado:
            avisos.append("o site não informa o desconto; confira no carrinho")
        if not c.conta_para_alvo:
            avisos.append("pode não valer para este produto, confira no carrinho")
        if avisos:
            linhas.append(f"   ↳ {'; '.join(avisos)}")
    if a.minimo_30_dias is not None:
        linhas.append(f"📊 Menor preço em 30 dias: {brl(a.minimo_30_dias)}")
    linhas.append({True: "🚚 Frete grátis", False: "🚚 Frete pago",
                   None: "🚚 Frete: confira na loja"}[o.frete_gratis])
    linhas.append(f"🎯 Seu alvo: {brl(a.produto.preco_alvo)}")
    linhas.append(f"🔗 {o.url}")
    return "\n".join(linhas)


def texto_falha(erro: ErroColeta) -> str:
    return (f"⚠️ Parei de conseguir monitorar *{erro.loja}*: {erro.motivo}.\n"
            "Vou tentar de novo na próxima hora (aviso no máximo 1x por dia).")


def texto_estou_vivo(produtos: list[Produto], n_lojas: int) -> str:
    nomes = "\n".join(f"• {p.nome} (alvo {brl(p.preco_alvo)})" for p in produtos)
    return (f"✅ Monitor de preços funcionando: {len(produtos)} produto(s) em {n_lojas} loja(s).\n"
            f"{nomes}")
