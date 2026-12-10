from decimal import Decimal

import pytest

from monitor.config import ConfigInvalida, carregar_produtos


def escrever(tmp_path, texto):
    arquivo = tmp_path / "produtos.yaml"
    arquivo.write_text(texto, encoding="utf-8")
    return arquivo


def test_carrega_produto_completo(tmp_path):
    arquivo = escrever(tmp_path, """
produtos:
  - id: raquete-a
    nome: Raquete A Pro 2026
    preco_alvo: 549.90
    obrigatorio: ["raquete a", "2026"]
    proibido: ["usado"]
    lojas:
      - loja: Loja BT
        url: https://lojabt.com.br/raquete-a
""")
    [p] = carregar_produtos(arquivo)
    assert p.id == "raquete-a"
    assert p.preco_alvo == Decimal("549.90")
    assert p.lojas[0].loja == "Loja BT"
    assert p.ativo is True


def test_ignora_produtos_inativos(tmp_path):
    arquivo = escrever(tmp_path, """
produtos:
  - {id: a, nome: A, preco_alvo: 10, obrigatorio: [a]}
  - {id: b, nome: B, preco_alvo: 10, obrigatorio: [b], ativo: false}
""")
    assert [p.id for p in carregar_produtos(arquivo)] == ["a"]


def test_ids_duplicados_sao_rejeitados(tmp_path):
    arquivo = escrever(tmp_path, """
produtos:
  - {id: a, nome: A, preco_alvo: 10, obrigatorio: [a]}
  - {id: a, nome: A2, preco_alvo: 10, obrigatorio: [a]}
""")
    with pytest.raises(ConfigInvalida, match="duplicado"):
        carregar_produtos(arquivo)


def test_preco_alvo_precisa_ser_positivo(tmp_path):
    arquivo = escrever(tmp_path, """
produtos:
  - {id: a, nome: A, preco_alvo: 0, obrigatorio: [a]}
""")
    with pytest.raises(ConfigInvalida):
        carregar_produtos(arquivo)


def test_produto_sem_palavras_obrigatorias_e_rejeitado(tmp_path):
    # sem 'obrigatorio' qualquer anúncio bateria, gerando alertas falsos
    arquivo = escrever(tmp_path, """
produtos:
  - {id: a, nome: A, preco_alvo: 10, obrigatorio: []}
""")
    with pytest.raises(ConfigInvalida):
        carregar_produtos(arquivo)


def test_arquivo_de_exemplo_do_repo_e_valido():
    carregar_produtos("produtos.yaml")


def test_lojas_so_no_pc_ficam_fora_da_nuvem():
    from monitor.models import PaginaLoja, Produto
    p = Produto(id="x", nome="x", preco_alvo=1, obrigatorio=["x"], lojas=[
        PaginaLoja(loja="A", url="https://a.com/p"),
        PaginaLoja(loja="B", url="https://b.com/p", so_no_pc=True)])
    assert [l.loja for l in p.para_ambiente(pc=False).lojas] == ["A"]
    assert [l.loja for l in p.para_ambiente(pc=True).lojas] == ["A", "B"]
