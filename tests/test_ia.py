"""Fase 3b: IA de normalização com guarda-corpo (só sugere produto do catálogo)."""
import pytest
from decimal import Decimal
from sqlmodel import SQLModel, Session, create_engine

from app import services
from app.ia import (SugestaoIA, NormalizadorFake, _validar,
                    RESOLVIDO, PERGUNTAR, SEM_SUGESTAO)
from app.models import Cliente, ItemPedido
from app.seed import catalogo_seed


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_validar_descarta_produto_fora_do_catalogo():
    sug = SugestaoIA(tipo=RESOLVIDO, produto_sugerido="Trufa Negra Importada")
    out = _validar(sug, catalogo_seed())
    assert out.tipo == SEM_SUGESTAO  # não existe no catálogo -> rebaixado


def test_validar_normaliza_para_canonico_exato():
    # 'cenoura' resolve para o canônico via resolvedor do catálogo
    sug = SugestaoIA(tipo=RESOLVIDO, produto_sugerido="cenoura")
    out = _validar(sug, catalogo_seed())
    assert out.tipo == RESOLVIDO
    assert out.produto_sugerido == "Cenoura"


def test_validar_preserva_perguntar():
    sug = SugestaoIA(tipo=PERGUNTAR, pergunta_cliente="Qual tipo de alface?")
    out = _validar(sug, catalogo_seed())
    assert out.tipo == PERGUNTAR
    assert out.pergunta_cliente == "Qual tipo de alface?"


def test_fake_corrige_typo_para_produto_real():
    sug = NormalizadorFake().sugerir("cenoras 2kg", catalogo_seed())
    assert sug.tipo == RESOLVIDO
    assert sug.produto_sugerido == "Cenoura"


def test_fake_sem_sugestao_para_coisa_inexistente():
    sug = NormalizadorFake().sugerir("caviar beluga", catalogo_seed())
    assert sug.tipo == SEM_SUGESTAO


def test_sugerir_item_grava_sugestao(session):
    services.garantir_seed(session)
    ped = services.processar_lote(session, services.garantir_seed(session),
                                  "Fulano\ncenoras 2kg\n")[0]
    from sqlmodel import select
    item = session.exec(select(ItemPedido).where(ItemPedido.pedido_id == ped.id)).all()[0]
    assert item.status == "PENDENTE"

    sug = services.sugerir_item(session, item.id, normalizador=NormalizadorFake())
    assert sug["tipo"] == RESOLVIDO
    assert sug["produto_sugerido"] == "Cenoura"


def test_aplicar_sugestao_recalcula_e_limpa_pendencia(session):
    services.garantir_seed(session)
    ped = services.processar_lote(session, services.garantir_seed(session),
                                  "Fulano\ncenoras 2kg\n")[0]
    from sqlmodel import select
    item = session.exec(select(ItemPedido).where(ItemPedido.pedido_id == ped.id)).all()[0]

    services.aplicar_sugestao(session, item.id, "Cenoura")
    session.refresh(item)
    assert item.produto_nome == "Cenoura"
    assert item.qtd_normalizada == Decimal("4")   # 2 kg de Cenoura (frações de 500g) -> 4
    assert "PRODUTO_NAO_RECONHECIDO" not in item.pendencias
    assert item.entregue is True


def test_aplicar_produto_inexistente_recusa(session):
    services.garantir_seed(session)
    ped = services.processar_lote(session, services.garantir_seed(session),
                                  "Fulano\ncenoras 2kg\n")[0]
    from sqlmodel import select
    item = session.exec(select(ItemPedido).where(ItemPedido.pedido_id == ped.id)).all()[0]
    antes = item.produto_nome
    services.aplicar_sugestao(session, item.id, "Produto Que Nao Existe")
    session.refresh(item)
    assert item.produto_nome == antes  # não mexeu
