"""Casos de pendência: fora do ciclo, produto desconhecido, cliente desconhecido (Q14)."""
from decimal import Decimal

from app.parser import parse_batch
from app.seed import catalogo_seed, clientes_seed

ENTRADA = """
Fulano de Tal
1 bandeja de morango
2 kg de manga
800g de brócolis

400g de couve flor
"""


def test_pendencias():
    batch = parse_batch(ENTRADA, catalogo_seed(), clientes_seed())
    p0 = batch.pedidos[0]

    # cliente desconhecido vira pendência mas o pedido continua (Q14: não compromete o cálculo)
    assert "CLIENTE_NAO_IDENTIFICADO" in p0.pendencias
    assert p0.cliente_conhecido is False

    # morango reconhecido mas fora do ciclo (indisponível na estação)
    morango = p0.itens[0]
    assert morango.produto_canonico == "Morango"
    assert "PRODUTO_FORA_DO_CICLO" in morango.pendencias
    assert morango.status == "PENDENTE"

    # manga não está no catálogo
    manga = p0.itens[1]
    assert manga.produto_canonico is None
    assert "PRODUTO_NAO_RECONHECIDO" in manga.pendencias

    # item válido segue normal mesmo com pendências acima
    brocolis = p0.itens[2]
    assert brocolis.produto_canonico == "Brócolis"
    assert brocolis.qtd_normalizada == Decimal("2")

    # item após linha em branco, sem cabeçalho novo -> continua no mesmo pedido
    couveflor = p0.itens[3]
    assert couveflor.produto_canonico == "Couve Flor"
    assert couveflor.qtd_normalizada == Decimal("1")  # 400/500=0,8 -> NEAREST -> 1
    assert "FRACAO_PARCIAL" in couveflor.pendencias


def test_qtd_assumida():
    batch = parse_batch("Christina Jijoca\nrepolho\n", catalogo_seed(), clientes_seed())
    item = batch.pedidos[0].itens[0]
    assert "QTD_ASSUMIDA" in item.pendencias
    assert item.qtd_normalizada == Decimal("1")
