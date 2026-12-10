"""Demonstração sem internet, sem Telegram e sem senhas: o código real, com lojas fictícias.

Uso:  python scripts/demo.py

Simula quatro rodadas do monitor sobre o produtos.yaml de exemplo e imprime as mensagens
que seriam enviadas. Nada é gravado em disco.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from monitor.coletores.lojas import ColetorLojas  # noqa: E402
from monitor.config import carregar_produtos  # noqa: E402
from monitor.estado import Estado  # noqa: E402
from monitor.execucao import executar  # noqa: E402

INICIO = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)
# (o que acontece, preço na Loja Azul, preço na Loja Verde). A Loja Cinza sempre bloqueia (403).
RODADAS = [
    ("preços acima do alvo; uma loja bloqueia", "599.90", "649.90"),
    ("a Loja Azul baixa, e o Pix fica abaixo do alvo", "549.90", "649.90"),
    ("nada mudou: não repete o alerta", "549.90", "649.90"),
    ("a Loja Azul baixa de novo", "499.90", "649.90"),
]


def pagina(preco: str) -> str:
    valor = float(preco)
    br = lambda v: f"R$ {v:.2f}".replace(".", ",")  # noqa: E731
    return ('<html><head><script type="application/ld+json">{"@type":"Product","name":"Fone Bluetooth Aurora X2",'
            f'"offers":{{"price":"{preco}","availability":"https://schema.org/InStock"}}}}</script></head>'
            f"<body><h1>Fone Bluetooth Aurora X2</h1><p>{br(valor)}</p><p>{br(valor * 0.9)} no Pix</p></body></html>")


def rodar() -> list[tuple[datetime, str, list[str]]]:
    produtos = carregar_produtos(RAIZ / "produtos.yaml")
    estado, saida = Estado(), []
    for i, (titulo, azul, verde) in enumerate(RODADAS):
        precos = {"loja-azul.example": azul, "loja-verde.example": verde}

        def responder(req: httpx.Request) -> httpx.Response:
            preco = precos.get(req.url.host)
            return httpx.Response(200, html=pagina(preco)) if preco else httpx.Response(403)

        http = httpx.Client(transport=httpx.MockTransport(responder))
        agora = INICIO + timedelta(hours=i)
        saida.append((agora, titulo, executar(produtos, estado, agora, lojas=ColetorLojas(http))))
    return saida


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    for i, (_, titulo, mensagens) in enumerate(rodar(), start=1):
        print(f"\n=== Rodada {i}: {titulo} ===")
        print("\n\n".join(mensagens) if mensagens else "(nenhuma mensagem)")


if __name__ == "__main__":
    main()
