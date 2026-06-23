"""Número solto, sem indicativo de medida (kg/g/un...), interpretado por grandeza:
- centenas+ (>=100)  -> gramas    ("100 de pepino" = 100 g)
- dezenas-  (<100)   -> unidade   ("2 pepinos"     = 2 unidades)
- com vírgula (1,5)  -> unidade de venda do produto (ex.: kg)
Produto vendido por peso pedido em unidade tem o preço estimado pelo peso médio.
"""
from decimal import Decimal
from types import SimpleNamespace

from app.parser import parse_batch
from app.seed import catalogo_seed, clientes_seed
from app.services import texto_conta_whatsapp


def _item(texto):
    b = parse_batch("Christina Jijoca\n" + texto + "\n", catalogo_seed(), clientes_seed())
    return b.pedidos[0].itens[0]


def test_centena_vira_gramas():
    it = _item("100 de pepino")                    # Pepino é vendido por kg
    assert it.produto_canonico == "Pepino"
    assert it.unidade_origem == "G"
    assert it.qtd_normalizada == Decimal("0.1")    # 100 g = 0,1 kg
    assert it.status == "OK"


def test_dezena_vira_unidade_em_produto_de_peso():
    it = _item("2 pepinos")                         # plural + número de dezena
    assert it.produto_canonico == "Pepino"
    assert it.unidade_origem == "UNIDADE"
    assert it.qtd_normalizada == Decimal("0.4")     # 2 un × 200 g (peso médio padrão)
    assert "PESO_MEDIO" in it.pendencias
    assert it.status == "OK"                         # peso médio sinaliza, não bloqueia


def test_dezena_em_produto_de_unidade():
    it = _item("2 alface")                           # Alface é vendida por unidade
    assert it.produto_canonico == "Alface Crespa"
    assert it.unidade_origem == "UNIDADE"
    assert it.qtd_normalizada == Decimal("2")
    assert "PESO_MEDIO" not in it.pendencias         # não é produto de peso


def test_centena_em_produto_de_unidade_conta_unidades():
    it = _item("100 alface")                         # 100 unidades, não 100 g
    assert it.produto_canonico == "Alface Crespa"
    assert it.qtd_normalizada == Decimal("100")
    assert it.status == "OK"


def test_decimal_continua_na_unidade_de_venda():
    it = _item("1,5 de pepino")                      # vírgula => kg (unidade de venda)
    assert it.unidade_origem is None
    assert it.qtd_normalizada == Decimal("1.5")


def test_conta_whatsapp_mostra_em_unidades():
    # produto de peso pedido por unidade: a conta mostra "un" com preço por unidade.
    it = SimpleNamespace(produto_nome="Pepino", unidade_venda="KG", unidade_origem="UNIDADE",
                         qtd_valor=Decimal("2"), qtd_normalizada=Decimal("0.4"),
                         preco_unit=Decimal("5.95"), subtotal=Decimal("2.38"))
    conta = {"pedido": SimpleNamespace(cliente_nome="Ana", cliente_texto="Ana", localidade="JERI"),
             "itens": [it], "avisos": [], "total": Decimal("2.38")}
    txt = texto_conta_whatsapp(conta, SimpleNamespace(rotulo="ciclo teste"))
    assert "2 un × R$ 1,19 = R$ 2,38" in txt
