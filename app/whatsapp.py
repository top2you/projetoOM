"""Recebimento de pedidos via WhatsApp Cloud API — FASE 3a.

Caminho oficial da Meta (ver docs/whatsapp.md): webhook HTTPS, dois números
(Q6), um por origem. Este módulo só entende o payload; a orquestração
(achar o cliente pelo telefone, gravar o pedido) fica em app.main/app.services.
"""
from __future__ import annotations

import hashlib
import hmac
from typing import Dict, List, Optional


def verificar_assinatura(corpo: bytes, assinatura: Optional[str], app_secret: str) -> bool:
    """Confere o header X-Hub-Signature-256 (HMAC-SHA256 do corpo bruto com o App Secret).
    Sem isso, qualquer um que descubra a URL do webhook pode forjar pedidos."""
    if not assinatura or not assinatura.startswith("sha256="):
        return False
    esperado = hmac.new(app_secret.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, assinatura.split("=", 1)[1])


def extrair_mensagens(payload: dict) -> List[Dict[str, Optional[str]]]:
    """Devolve [{'telefone', 'texto', 'phone_number_id'}] a partir do JSON do webhook.
    Ignora eventos que não sejam mensagem de texto (confirmação de entrega, mídia, etc.)."""
    out: List[Dict[str, Optional[str]]] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            phone_number_id = value.get("metadata", {}).get("phone_number_id")
            for msg in value.get("messages", []):
                if msg.get("type") != "text":
                    continue
                out.append({
                    "telefone": msg.get("from", ""),
                    "texto": msg.get("text", {}).get("body", ""),
                    "phone_number_id": phone_number_id,
                })
    return out
