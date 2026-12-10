"""Leitura e validação do produtos.yaml."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml
from pydantic import ValidationError

from monitor.models import Produto


class ConfigInvalida(Exception):
    pass


def carregar_produtos(caminho: str | Path) -> list[Produto]:
    """Lê o arquivo, valida todos os produtos e devolve só os ativos."""
    dados = yaml.safe_load(Path(caminho).read_text(encoding="utf-8")) or {}
    brutos = dados.get("produtos") or []

    produtos = []
    for i, bruto in enumerate(brutos, start=1):
        try:
            produtos.append(Produto.model_validate(bruto))
        except ValidationError as e:
            nome = (bruto or {}).get("id", f"#{i}")
            raise ConfigInvalida(f"produto {nome} inválido:\n{e}") from e

    repetidos = [pid for pid, n in Counter(p.id for p in produtos).items() if n > 1]
    if repetidos:
        raise ConfigInvalida(f"id duplicado: {', '.join(repetidos)}")

    return [p for p in produtos if p.ativo]
