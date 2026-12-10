"""Memória entre execuções: histórico de preços, alertas já enviados, avisos de falha.

Fica num JSON (`.estado/estado.json`). No GitHub Actions ele é salvo entre execuções.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

BRASILIA = timezone(timedelta(hours=-3))   # sem horário de verão desde 2019
DIAS_HISTORICO = 30


def hoje(agora: datetime) -> date:
    return agora.astimezone(BRASILIA).date()


@dataclass
class EstadoOferta:
    minimos_por_dia: dict[str, Decimal] = field(default_factory=dict)  # "2026-12-03" -> menor preço do dia
    ultimo_preco: Decimal | None = None       # melhor preço na execução anterior
    em_alerta: bool = False                   # já avisamos e segue abaixo do alvo
    preco_ultimo_alerta: Decimal | None = None

    def registrar(self, preco: Decimal, agora: datetime) -> None:
        dia = hoje(agora)
        chave = dia.isoformat()
        atual = self.minimos_por_dia.get(chave)
        self.minimos_por_dia[chave] = preco if atual is None else min(atual, preco)
        limite = (dia - timedelta(days=DIAS_HISTORICO)).isoformat()
        self.minimos_por_dia = {d: p for d, p in self.minimos_por_dia.items() if d > limite}
        self.ultimo_preco = preco

    def minimo_30_dias(self, agora: datetime, excluir_hoje: bool = True) -> Decimal | None:
        chave_hoje = hoje(agora).isoformat()
        precos = [p for d, p in self.minimos_por_dia.items() if not (excluir_hoje and d == chave_hoje)]
        return min(precos) if precos else None


@dataclass
class Estado:
    ofertas: dict[str, EstadoOferta] = field(default_factory=dict)
    ultima_falha_avisada: dict[str, str] = field(default_factory=dict)   # loja -> "2026-12-03"
    ultimo_estou_vivo: str | None = None                                # ISO datetime

    @staticmethod
    def chave(produto_id: str, url: str) -> str:
        return f"{produto_id}|{url}"

    def oferta(self, produto_id: str, url: str) -> EstadoOferta:
        return self.ofertas.setdefault(self.chave(produto_id, url), EstadoOferta())

    # --- persistência -------------------------------------------------------------
    @classmethod
    def carregar(cls, caminho: str | Path) -> Estado:
        arq = Path(caminho)
        if not arq.exists():
            return cls()
        bruto = json.loads(arq.read_text(encoding="utf-8"))
        dec = lambda v: None if v is None else Decimal(v)  # noqa: E731
        ofertas = {
            k: EstadoOferta(
                minimos_por_dia={d: Decimal(p) for d, p in o.get("minimos_por_dia", {}).items()},
                ultimo_preco=dec(o.get("ultimo_preco")),
                em_alerta=o.get("em_alerta", False),
                preco_ultimo_alerta=dec(o.get("preco_ultimo_alerta")),
            )
            for k, o in bruto.get("ofertas", {}).items()
        }
        return cls(ofertas, bruto.get("ultima_falha_avisada", {}), bruto.get("ultimo_estou_vivo"))

    def salvar(self, caminho: str | Path) -> None:
        txt = lambda v: None if v is None else str(v)  # noqa: E731
        dados = {
            "ofertas": {
                k: {"minimos_por_dia": {d: str(p) for d, p in o.minimos_por_dia.items()},
                    "ultimo_preco": txt(o.ultimo_preco),
                    "em_alerta": o.em_alerta,
                    "preco_ultimo_alerta": txt(o.preco_ultimo_alerta)}
                for k, o in self.ofertas.items()
            },
            "ultima_falha_avisada": self.ultima_falha_avisada,
            "ultimo_estou_vivo": self.ultimo_estou_vivo,
        }
        arq = Path(caminho)
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(dados, indent=1, ensure_ascii=False), encoding="utf-8")
