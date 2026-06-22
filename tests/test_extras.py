"""Produtos extras (parceiros locais) e desambiguação por tamanho/tipo."""
from decimal import Decimal

from app.parser import parse_batch
from app.seed import catalogo_seed, clientes_seed


def _itens(texto):
    b = parse_batch(texto, catalogo_seed(), clientes_seed())
    return b.pedidos[0].itens


def test_extras_resolvem():
    itens = _itens("Christina Jijoca\n1 tofu\n2 açaí\n1 bandeja de ovos\n")
    assert itens[0].produto_canonico == "Tofu"
    assert itens[1].produto_canonico == "Açaí Especial"
    assert itens[2].produto_canonico == "Ovos caipira"
    assert itens[2].categoria == "PARCEIRO_LOCAL"


def test_ambiguidade_sem_tamanho():
    itens = _itens("Christina Jijoca\n1 óleo de coco\n2 mel\n")
    oleo = itens[0]
    assert oleo.produto_canonico is None
    assert "PRODUTO_AMBIGUO" in oleo.pendencias
    assert len(oleo.ambiguidade) == 3            # 200ml, 275ml, sem sabor
    mel = itens[1]
    assert "PRODUTO_AMBIGUO" in mel.pendencias
    assert len(mel.ambiguidade) == 5             # 5 tipos de mel


def test_desambigua_por_tamanho():
    itens = _itens("Christina Jijoca\n1 óleo de coco 500ml\n1 kombucha 500ml\n")
    assert itens[0].produto_canonico == "Óleo de Coco sem Sabor"
    assert itens[1].produto_canonico == "Kombucha 500ml"


def test_manga_nao_vira_molho():
    # "manga" (fruta, fora do catálogo) não pode casar com "Molho de Manga"
    itens = _itens("Christina Jijoca\n1 kg de manga\n")
    assert itens[0].produto_canonico is None
    assert "PRODUTO_NAO_RECONHECIDO" in itens[0].pendencias
