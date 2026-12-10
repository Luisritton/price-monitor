"""Envio das mensagens pelo Telegram."""
from __future__ import annotations

import os
import time

import httpx

LIMITE_TELEGRAM = 4096
TENTATIVAS = 3


class ErroEnvio(Exception):
    pass


def _partes(texto: str) -> list[str]:
    """Quebra em pedaços que cabem no Telegram, cortando em linhas."""
    partes, atual = [], ""
    for linha in texto.splitlines(keepends=True):
        if len(atual) + len(linha) > LIMITE_TELEGRAM and atual:
            partes.append(atual)
            atual = ""
        atual += linha[:LIMITE_TELEGRAM]
    if atual:
        partes.append(atual)
    return partes or [texto]


class Telegram:
    def __init__(self, token: str, chat_id: str, http: httpx.Client | None = None, pausa=time.sleep):
        self.token, self.chat_id = token, chat_id
        self.http = http or httpx.Client(timeout=20)
        self.pausa = pausa

    def _post(self, parte: str) -> httpx.Response:
        """Tenta até 3 vezes em erro de rede ou 5xx (a conexão com o Telegram falha de vez em quando)."""
        for tentativa in range(1, TENTATIVAS + 1):
            try:
                resp = self.http.post(
                    f"https://api.telegram.org/bot{self.token}/sendMessage",
                    json={"chat_id": self.chat_id, "text": parte, "disable_web_page_preview": False})
                if resp.status_code < 500 or tentativa == TENTATIVAS:
                    return resp
            except httpx.HTTPError as e:
                if tentativa == TENTATIVAS:
                    # nunca inclui a URL (ela contém o token)
                    raise ErroEnvio(f"falha de rede ao falar com o Telegram ({type(e).__name__})") from None
            self.pausa(tentativa * 2)
        raise AssertionError("inalcançável")

    def enviar(self, texto: str) -> None:
        for parte in _partes(texto):
            resp = self._post(parte)
            if resp.status_code != 200:
                try:
                    motivo = resp.json().get("description", "")
                except ValueError:
                    motivo = ""
                raise ErroEnvio(f"Telegram recusou a mensagem (HTTP {resp.status_code}): {motivo}")


def criar_notificador(http: httpx.Client | None = None) -> Telegram | None:
    """None se o Telegram ainda não foi configurado no .env / Secrets."""
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return None
    return Telegram(token, chat, http)
