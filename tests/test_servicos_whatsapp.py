"""Fase 3a: cliente identificado pelo telefone (Cloud API), sem depender do nome digitado."""
import pytest
from sqlmodel import SQLModel, Session, create_engine

from app import services
from app.models import Cliente


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_telefone_bate_ignorando_ddi_e_formatacao(session):
    session.add(Cliente(nome="Christina", localidade="JIJOCA", telefone="(88) 99999-0001"))
    session.commit()
    achado = services.encontrar_cliente_por_telefone(session, "5588999990001")
    assert achado is not None
    assert achado.nome == "Christina"


def test_telefone_desconhecido_nao_acha_ninguem(session):
    session.add(Cliente(nome="Christina", localidade="JIJOCA", telefone="88999990001"))
    session.commit()
    assert services.encontrar_cliente_por_telefone(session, "5511888887777") is None


def test_mensagem_de_cliente_conhecido_pula_pendencia_de_identificacao(session):
    ciclo = services.garantir_seed(session)
    cliente = Cliente(nome="Christina", localidade="JIJOCA", telefone="88999990001")
    session.add(cliente)
    session.commit()
    session.refresh(cliente)

    pedido = services.processar_mensagem_whatsapp(
        session, ciclo, "5588999990001", "2 alface", "numero-central", cliente=cliente)

    assert pedido.cliente_id == cliente.id
    assert "CLIENTE_NAO_IDENTIFICADO" not in pedido.pendencias


def test_mensagens_acumulam_sem_duplicar_pedido(session):
    ciclo = services.garantir_seed(session)
    cliente = Cliente(nome="Adriano", localidade="JERI", telefone="88999990002")
    session.add(cliente)
    session.commit()
    session.refresh(cliente)

    services.processar_mensagem_whatsapp(
        session, ciclo, "5588999990002", "2 alface", "numero-central", cliente=cliente)
    pedido = services.processar_mensagem_whatsapp(
        session, ciclo, "5588999990002", "1kg cenoura", "numero-central", cliente=cliente)

    _, by_pedido = services.itens_do_ciclo(session, ciclo.id)
    nomes = sorted(it.produto_nome for it in by_pedido[pedido.id])
    assert nomes == ["Alface Crespa", "Cenoura"]
    assert pedido.versao == 2


def test_telefone_sem_cadastro_vira_pendencia_mas_nao_descarta(session):
    ciclo = services.garantir_seed(session)
    pedido = services.processar_mensagem_whatsapp(
        session, ciclo, "5511777776666", "2 alface", "numero-central", cliente=None)

    assert pedido.cliente_id is None
    assert "CLIENTE_NAO_IDENTIFICADO" in pedido.pendencias
    assert pedido.status == "PENDENTE"
