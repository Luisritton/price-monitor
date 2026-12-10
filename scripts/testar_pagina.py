"""Testa a extração de preço numa página de produto real.

Uso:  .venv\\Scripts\\python scripts\\testar_pagina.py <url> [<url> ...]
Útil na descoberta de lojas: confirma que a página é legível antes de entrar no produtos.yaml.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor.coletores.base import ErroColeta  # noqa: E402
from monitor.coletores.lojas import RE_DESAFIO, ColetorLojas  # noqa: E402
from monitor.coletores.paginas import extrair  # noqa: E402


def main() -> None:
    http = ColetorLojas().http
    for url in sys.argv[1:]:
        print(f"\n== {url}")
        try:
            r = http.get(url)
        except Exception as e:  # noqa: BLE001
            print("   falha:", e)
            continue
        if r.status_code != 200 or RE_DESAFIO.search(r.text[:5000]):
            print(f"   bloqueado/indisponível (HTTP {r.status_code})")
            continue
        d = extrair(r.content, url)
        for campo, valor in vars(d).items():
            print(f"   {campo:12} {valor}")


if __name__ == "__main__":
    main()
