"""Teste-ouro do parser — deve passar ANTES de liberar o resto do sistema.

Usa o catálogo REAL do Coletivo OM (app/seed.py). qtd_bruta = a expressão de
quantidade extraída (ex.: "800g", "400g"), não a linha inteira.
"""
from decimal import Decimal

from app.parser import parse_batch
from app.seed import catalogo_seed, clientes_seed

ENTRADA = """
Christina Jijoca
800g de brócolis
300g de repolho
2 maços de couve
1,5 kg de tomate

Adriano Jeri
500g de cenoura
2 alface
brocolis 400g
"""

# cliente, localidade, produto, qtd_bruta, qtd_normalizada, unidade_venda, status
ESPERADO = [
    ("Christina", "JIJOCA", "Brócolis",       "800g",    Decimal("2"),   "FRACAO",  "OK"),
    ("Christina", "JIJOCA", "Repolho Verde",  "300g",    Decimal("0.3"), "KG",      "OK"),
    ("Christina", "JIJOCA", "Couve Manteiga", "2 maços", Decimal("2"),   "MACO",    "OK"),
    ("Christina", "JIJOCA", "Tomate Mesa",    "1,5 kg",  Decimal("1.5"), "KG",      "OK"),
    ("Adriano",   "JERI",   "Cenoura",        "500g",    Decimal("1"),   "FRACAO",  "OK"),
    ("Adriano",   "JERI",   "Alface Crespa",  "2",       Decimal("2"),   "UNIDADE", "OK"),
    ("Adriano",   "JERI",   "Brócolis",       "400g",    Decimal("1"),   "FRACAO",  "OK"),
]


def _achatar(batch):
    linhas = []
    for ped in batch.pedidos:
        for it in ped.itens:
            linhas.append((
                ped.cliente_nome, ped.localidade, it.produto_canonico,
                it.qtd_bruta, it.qtd_normalizada, it.unidade_venda, it.status,
            ))
    return linhas


def test_parser_ouro():
    batch = parse_batch(ENTRADA, catalogo_seed(), clientes_seed())
    linhas = _achatar(batch)
    assert len(linhas) == len(ESPERADO), linhas
    for got, exp in zip(linhas, ESPERADO):
        assert got == exp, f"\nesperado: {exp}\nobtido:   {got}"


def test_segmentacao_e_localidade():
    batch = parse_batch(ENTRADA, catalogo_seed(), clientes_seed())
    assert len(batch.pedidos) == 2
    assert batch.pedidos[0].cliente_nome == "Christina"
    assert batch.pedidos[0].localidade == "JIJOCA"
    assert batch.pedidos[0].cliente_conhecido is True
    assert batch.pedidos[1].localidade == "JERI"


def test_subtotais_e_custo():
    batch = parse_batch(ENTRADA, catalogo_seed(), clientes_seed())
    brocolis = batch.pedidos[0].itens[0]
    assert brocolis.preco_unit == Decimal("9.50")
    assert brocolis.subtotal == Decimal("19.00")   # 2 frações x 9,50
    assert brocolis.custo_unit == Decimal("6.00")
    assert brocolis.custo_subtotal == Decimal("12.00")  # margem prevista = 7,00


def test_apelidos():
    # jerimum -> Abóbora Menina; mandioca -> Macaxeira; funcho -> Erva Doce
    batch = parse_batch("Christina Jijoca\n2 kg de jerimum\n1 kg de mandioca\n",
                        catalogo_seed(), clientes_seed())
    itens = batch.pedidos[0].itens
    assert itens[0].produto_canonico == "Abóbora Menina"
    assert itens[1].produto_canonico == "Macaxeira"
