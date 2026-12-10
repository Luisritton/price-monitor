"""Ponto de entrada: `python -m monitor` (uma rodada; o agendamento chama de hora em hora).

Mensagens são impressas e, com TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID configurados, enviadas ao Telegram.

Sem argumentos: rodada da nuvem (GitHub), que pula as lojas marcadas `so_no_pc`.
`--pc`: rodada do PC, com TODAS as lojas (as `so_no_pc` bloqueiam o GitHub, e o agendamento do
GitHub pula muitas execuções, então o PC cobre as outras também); usa estado próprio (.estado/estado-pc.json) e não manda o "estou vivo".
"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from monitor.ambiente import carregar_env
from monitor.coletores.lojas import ColetorLojas
from monitor.coletores.mercadolivre import ArquivoToken, AutenticacaoML, ColetorMercadoLivre
from monitor.config import ConfigInvalida, carregar_produtos
from monitor.estado import Estado
from monitor.execucao import executar
from monitor.notificar import ErroEnvio, criar_notificador

ARQ_ESTADO = Path(".estado/estado.json")
ARQ_ESTADO_PC = Path(".estado/estado-pc.json")
ARQ_TOKEN_ML = Path(".estado/ml_token.json")


def _coletor_ml() -> ColetorMercadoLivre | None:
    cid, secret = os.environ.get("ML_CLIENT_ID"), os.environ.get("ML_CLIENT_SECRET")
    if not (cid and secret and ARQ_TOKEN_ML.exists()):
        return None   # app do Mercado Livre ainda não liberado/autorizado
    return ColetorMercadoLivre(AutenticacaoML(cid, secret, ArquivoToken(ARQ_TOKEN_ML)))


def main() -> int:
    for fluxo in (sys.stdout, sys.stderr):   # terminal do Windows não imprime emoji sem isso
        fluxo.reconfigure(encoding="utf-8", errors="replace")
    carregar_env()
    try:
        produtos = carregar_produtos("produtos.yaml")
    except ConfigInvalida as e:
        print(f"Erro no produtos.yaml: {e}", file=sys.stderr)
        return 1

    pc = "--pc" in sys.argv[1:]
    produtos = [p for p in (p.para_ambiente(pc) for p in produtos) if p.lojas or not pc]
    arq_estado = ARQ_ESTADO_PC if pc else ARQ_ESTADO
    estado = Estado.carregar(arq_estado)
    ml = None if pc else _coletor_ml()
    print(f"[{'PC' if pc else 'nuvem'}] {len(produtos)} produto(s) ativo(s); "
          f"Mercado Livre {'ativo' if ml else 'desligado'}.")

    mensagens = executar(produtos, estado, datetime.now(timezone.utc), lojas=ColetorLojas(), ml=ml,
                         com_estou_vivo=not pc)
    notificador = criar_notificador()
    if mensagens and notificador is None:
        print("Telegram não configurado: mensagens só impressas.", file=sys.stderr)
    for m in mensagens:
        print("\n" + m)
        if notificador:
            try:
                notificador.enviar(m)
            except ErroEnvio as e:
                # não salva o estado: na próxima rodada o alerta é calculado de novo
                print(f"Erro ao enviar: {e}", file=sys.stderr)
                return 1
    estado.salvar(arq_estado)   # só depois de enviar tudo, para não perder alertas
    return 0


if __name__ == "__main__":
    sys.exit(main())
