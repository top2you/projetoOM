"""Webhook do WhatsApp Cloud API (fase 3a): assinatura e extração de mensagens."""
from app.whatsapp import verificar_assinatura, extrair_mensagens

SECRET = "segredo-do-app"


def _assinar(corpo: bytes) -> str:
    import hashlib
    import hmac
    return "sha256=" + hmac.new(SECRET.encode(), corpo, hashlib.sha256).hexdigest()


def test_assinatura_valida():
    corpo = b'{"entry": []}'
    assert verificar_assinatura(corpo, _assinar(corpo), SECRET) is True


def test_assinatura_invalida_ou_ausente():
    corpo = b'{"entry": []}'
    assert verificar_assinatura(corpo, "sha256=lixo", SECRET) is False
    assert verificar_assinatura(corpo, None, SECRET) is False
    assert verificar_assinatura(corpo, "token-sem-prefixo", SECRET) is False


PAYLOAD = {
    "entry": [{
        "changes": [{
            "value": {
                "metadata": {"phone_number_id": "1111"},
                "messages": [
                    {"type": "text", "from": "5588999990001",
                     "text": {"body": "2 alface\n1kg cenoura"}},
                    {"type": "image", "from": "5588999990001"},  # ignorado
                ],
            },
        }],
    }],
}


def test_extrair_mensagens_ignora_nao_texto():
    msgs = extrair_mensagens(PAYLOAD)
    assert len(msgs) == 1
    assert msgs[0] == {
        "telefone": "5588999990001",
        "texto": "2 alface\n1kg cenoura",
        "phone_number_id": "1111",
    }


def test_extrair_mensagens_payload_sem_messages():
    assert extrair_mensagens({"entry": [{"changes": [{"value": {}}]}]}) == []
