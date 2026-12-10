"""Testa a API real do Mercado Livre com o token salvo.

Uso:  .venv\\Scripts\\python scripts\\testar_ml.py "fone bluetooth"
"""
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor.ambiente import carregar_env, exigir  # noqa: E402
from monitor.coletores.mercadolivre import API, ArquivoToken, AutenticacaoML  # noqa: E402


def main() -> None:
    carregar_env()
    cid, secret = exigir("ML_CLIENT_ID", "ML_CLIENT_SECRET")
    termo = sys.argv[1] if len(sys.argv) > 1 else "fone bluetooth"
    token = AutenticacaoML(cid, secret, ArquivoToken(".estado/ml_token.json")).access_token()
    h = {"Authorization": f"Bearer {token}"}

    testes = {
        "busca livre": (f"{API}/sites/MLB/search", {"q": termo, "condition": "new", "limit": 5}),
        "minha conta": (f"{API}/users/me", None),
        "catálogo": (f"{API}/products/search", {"status": "active", "site_id": "MLB", "q": termo}),
    }
    for nome, (url, params) in testes.items():
        r = httpx.get(url, params=params, headers=h, timeout=30)
        print(f"\n== {nome}: HTTP {r.status_code}")
        if r.status_code != 200:
            print("  ", r.text[:300])
            continue
        corpo = r.json()
        for it in corpo.get("results", [])[:5]:
            print(f"   - {it.get('title') or it.get('name')} | R$ {it.get('price')} | "
                  f"{it.get('condition')} | {it.get('permalink') or it.get('id')}")
        if nome == "minha conta":
            print("   ok, conta:", corpo.get("nickname"))


if __name__ == "__main__":
    main()
