"""Persistência (SQLite via SQLModel). O catálogo de produtos vive em seed.py (memória);
aqui guardamos o que é estado: ciclos, clientes, pedidos, itens e pagamento.
"""
from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from sqlmodel import Field, SQLModel, Column, JSON


class Ciclo(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    rotulo: str
    prazo: Optional[str] = None       # Q9: domingo 22h59
    entrega: Optional[str] = None     # Q9: terça
    frequencia: str = "QUINZENAL"     # Q12 (meta: SEMANAL)
    status: str = "ABERTO"            # ABERTO | FECHADO
    criado_em: datetime = Field(default_factory=datetime.utcnow)


class PontoReferencia(SQLModel, table=True):
    """Rota / ponto de referência — como o Eduardo organiza as entregas, em vez de endereço.
    Resolve nome popular vs. nome do Maps e ruas com nome repetido (apelidos)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    localidade: str                                  # JERI | JIJOCA | ...
    nome: str                                        # "Condomínio Conduru 1", "Rota Praia"
    aliases: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    ordem: int = 0                                   # ordem na rota de entrega


class Cliente(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    nome: str
    localidade: Optional[str] = None  # Q7: vem no nome do contato
    telefone: Optional[str] = None
    prioridade: bool = False          # Q18: gestantes/filhos
    # endereçamento por referência (em vez de rua/número):
    ponto_referencia_id: Optional[int] = Field(default=None, foreign_key="pontoreferencia.id")
    complemento: Optional[str] = None        # "casa azul, portão verde, ao lado da padaria"
    localizacao_pin: Optional[str] = None    # link do pin do WhatsApp OU Plus Code
    tipo_entrega: str = "ENTREGA"            # ENTREGA | RETIRADA


class Pedido(SQLModel, table=True):
    """Identidade = (ciclo, cliente). Re-colar atualiza (nova versão), não duplica (Q11)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    ciclo_id: int = Field(foreign_key="ciclo.id")
    cliente_id: Optional[int] = Field(default=None, foreign_key="cliente.id")
    cliente_texto: str
    cliente_nome: Optional[str] = None
    localidade: Optional[str] = None
    origem: Optional[str] = None      # Q6: qual número recebeu
    atrasado: bool = False            # Q10
    status: str = "OK"                # OK | PENDENTE
    pendencias: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    versao: int = 1
    # WhatsApp (fase 3a): histórico bruto das mensagens recebidas deste cliente
    # neste ciclo — reprocessado inteiro a cada mensagem nova (Q11: acumula, não duplica).
    mensagens_whatsapp: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    # pagamento (Q19/Q20) — a conta == o pedido no ciclo
    pago: bool = False
    pago_em: Optional[datetime] = None
    comprovante_ref: Optional[str] = None
    criado_em: datetime = Field(default_factory=datetime.utcnow)


class ItemPedido(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    pedido_id: int = Field(foreign_key="pedido.id")
    produto_nome: Optional[str] = None     # canônico (snapshot)
    produto_texto: str = ""
    categoria: Optional[str] = None
    qtd_bruta: str = ""
    linha_bruta: str = ""
    unidade_origem: Optional[str] = None
    qtd_valor: Optional[Decimal] = None
    qtd_normalizada: Optional[Decimal] = None
    unidade_venda: Optional[str] = None
    preco_unit: Optional[Decimal] = None
    subtotal: Optional[Decimal] = None
    custo_unit: Optional[Decimal] = None       # margem prevista (Q8)
    custo_subtotal: Optional[Decimal] = None
    entregue: bool = True                  # vira False na partilha/indisponível (Q10/Q18)
    status: str = "OK"
    pendencias: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    ambiguidade: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    # sugestão de normalização por IA (fase 3b) — só preenchida sob demanda, para item
    # pendente. {"tipo", "produto_sugerido", "pergunta_cliente", "raciocinio"}. A IA nunca
    # grava direto: o operador (ou o cliente, via WhatsApp) confirma antes de aplicar.
    sugestao_ia: Optional[dict] = Field(default=None, sa_column=Column(JSON))
