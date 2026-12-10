"""Descobre o seu chat_id (a partir da mensagem que você mandou ao bot), grava no .env
e envia uma mensagem de teste. Uso: .venv\\Scripts\\python scripts\\configurar_telegram.py

O token nunca é impresso.
"""
import os
import re
import sys
from pathlib import Path

import httpx

from monitor.ambiente import carregar_env
from monitor.notificar import ErroEnvio, Telegram

carregar_env()
token = os.environ.get("TELEGRAM_BOT_TOKEN")
if not token:
    sys.exit("Falta TELEGRAM_BOT_TOKEN no .env")

try:
    resp = httpx.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20)
except httpx.HTTPError as e:
    sys.exit(f"Falha de rede ({type(e).__name__})")
if resp.status_code != 200:
    sys.exit(f"Telegram recusou o token (HTTP {resp.status_code}). Confira o TELEGRAM_BOT_TOKEN.")

chats = {}
for u in resp.json().get("result", []):
    msg = u.get("message") or u.get("edited_message")
    if msg and msg["chat"].get("type") == "private":
        chats[msg["chat"]["id"]] = msg["chat"].get("first_name", "")
if not chats:
    sys.exit("Nenhuma mensagem encontrada. Abra o bot no Telegram, envie 'oi' e rode de novo.")
if len(chats) > 1:
    sys.exit(f"Mais de uma conversa achada ({len(chats)}); preencha o TELEGRAM_CHAT_ID no .env à mão.")

chat_id = next(iter(chats))
env = Path(".env")
texto = env.read_text(encoding="utf-8")
if re.search(r"^TELEGRAM_CHAT_ID=.*$", texto, re.M):
    texto = re.sub(r"^TELEGRAM_CHAT_ID=.*$", f"TELEGRAM_CHAT_ID={chat_id}", texto, flags=re.M)
else:
    texto += f"\nTELEGRAM_CHAT_ID={chat_id}\n"
env.write_text(texto, encoding="utf-8")
print("chat_id gravado no .env")

try:
    Telegram(token, str(chat_id)).enviar("✅ Monitor de preços conectado ao Telegram. Os alertas vão chegar aqui.")
except ErroEnvio as e:
    sys.exit(f"Envio de teste falhou: {e}")
print("Mensagem de teste enviada.")
