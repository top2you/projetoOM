"""Porta de origem de mensagens (MessageSource) — FASE 3, NÃO implementada.

São dois números (Q6): um para Jeri/Jijoca/Preá/Barrinha, outro para Sobral.
Cada origem restringe o conjunto de localidades possíveis.

Ver docs/whatsapp.md para os três caminhos e os riscos. Caminho preferido:
Cloud API oficial da Meta para recebimento 1-a-1. Nada conectado nesta fase.
"""
from __future__ import annotations

from typing import List, Protocol


class MessageSource(Protocol):
    """Porta: uma fonte de mensagens que entrega texto colável de pedidos."""

    origem: str
    localidades: List[str]

    def coletar(self) -> str:
        """Devolve o texto bruto dos pedidos recebidos desde a última coleta."""
        ...


class PastedTextSource:
    """Implementação atual: o operador cola o texto manualmente."""

    def __init__(self, origem: str, localidades: List[str], texto: str = ""):
        self.origem = origem
        self.localidades = localidades
        self._texto = texto

    def coletar(self) -> str:
        return self._texto


class WhatsAppCloudSource:
    """FASE 3 — stub. Cloud API oficial (Meta) para recebimento 1-a-1."""

    def __init__(self, origem: str, localidades: List[str]):
        self.origem = origem
        self.localidades = localidades

    def coletar(self) -> str:  # pragma: no cover
        raise NotImplementedError(
            "Integração WhatsApp é fase 3. Ver docs/whatsapp.md. "
            "Caminho seguro: WhatsApp Cloud API oficial para recebimento 1-a-1."
        )
