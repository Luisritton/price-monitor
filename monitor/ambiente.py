"""Lê variáveis do .env local (no GitHub elas vêm dos Secrets, já no ambiente)."""
from __future__ import annotations

import os
from pathlib import Path


def carregar_env(caminho: str | Path = ".env") -> None:
    arq = Path(caminho)
    if not arq.exists():
        return
    for linha in arq.read_text(encoding="utf-8").splitlines():
        linha = linha.split("#", 1)[0].strip()
        if "=" in linha:
            chave, valor = linha.split("=", 1)
            if valor.strip():
                os.environ.setdefault(chave.strip(), valor.strip())


def exigir(*nomes: str) -> list[str]:
    faltando = [n for n in nomes if not os.environ.get(n)]
    if faltando:
        raise SystemExit(f"Faltam no .env: {', '.join(faltando)}")
    return [os.environ[n] for n in nomes]
