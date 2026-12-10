"""Autoriza o app no Mercado Livre (fazer uma vez, ou quando o acesso expirar).

Uso:  .venv\\Scripts\\python scripts\\autorizar_ml.py
Lê ML_CLIENT_ID, ML_CLIENT_SECRET e ML_REDIRECT_URI do .env e grava o token em .estado/ml_token.json.
"""
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor.ambiente import carregar_env, exigir  # noqa: E402
from monitor.coletores.mercadolivre import API, ArquivoToken  # noqa: E402

TOKEN = Path(".estado/ml_token.json")


def main() -> None:
    carregar_env()
    client_id, secret, redirect = exigir("ML_CLIENT_ID", "ML_CLIENT_SECRET", "ML_REDIRECT_URI")

    url = "https://auth.mercadolivre.com.br/authorization?" + urlencode(
        {"response_type": "code", "client_id": client_id, "redirect_uri": redirect})
    print("1) Vou abrir o Mercado Livre no navegador. Entre na sua conta e clique em PERMITIR.")
    print(f"   (se não abrir, copie: {url})")
    webbrowser.open(url)
    print(f"2) Você será levado para {redirect}?code=... — copie o ENDEREÇO INTEIRO da barra.")
    colado = input("Cole aqui o endereço e tecle Enter: ").strip()

    code = parse_qs(urlparse(colado).query).get("code", [colado])[0]
    resp = httpx.post(f"{API}/oauth/token", headers={"accept": "application/json"}, data={
        "grant_type": "authorization_code", "client_id": client_id,
        "client_secret": secret, "code": code, "redirect_uri": redirect})
    if resp.status_code != 200:
        raise SystemExit(f"Falhou (HTTP {resp.status_code}): {resp.text}\n"
                         "O code vale poucos minutos e só uma vez — rode de novo.")
    corpo = resp.json()
    if "refresh_token" not in corpo:
        raise SystemExit("Veio sem refresh_token: marque a permissão 'offline_access' no app.")
    ArquivoToken(TOKEN).salvar({"access_token": corpo["access_token"],
                                "refresh_token": corpo["refresh_token"],
                                "expira_em": time.time() + corpo.get("expires_in", 21600)})
    print(f"Pronto! Acesso salvo em {TOKEN} (escopo: {corpo.get('scope')}).")


if __name__ == "__main__":
    main()
