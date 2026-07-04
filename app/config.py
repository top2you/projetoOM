"""Configuração do sistema — valores derivados do questionário do Eduardo (jun/2026).

Cada chave corresponde a uma resposta do questionário. Onde a resposta foi clara,
o padrão JÁ é a decisão dele. Onde resta ambiguidade fina, há um TODO(confirmar).
Mudar uma regra de negócio = editar aqui, não reescrever código.
"""
from __future__ import annotations

from decimal import Decimal
from enum import Enum


class Arredondamento(str, Enum):
    NEAREST = "NEAREST"  # arredonda para o inteiro mais próximo
    CEIL = "CEIL"        # sempre para cima
    FLOOR = "FLOOR"      # sempre para baixo


class Settings:
    # Q2 — fração por peso. CONFIRMADO: "escolhe o exemplar de peso mais próximo" => NEAREST.
    # A cobrança final ajusta ao peso real enviado (nota manual na hora da entrega).
    ARREDONDAMENTO_FRACAO: Arredondamento = Arredondamento.NEAREST

    # Q11 — pedido sem quantidade explícita.
    QTD_PADRAO_AUSENTE: Decimal = Decimal("1")

    # Número SOLTO (sem indicativo de medida: kg/g/un...). Heurística por grandeza:
    #   inteiro >= LIMITE_GRAMAS_G  -> gramas   ("100 de pepino" = 100 g)
    #   inteiro  < LIMITE_GRAMAS_G  -> unidade  ("2 pepinos"     = 2 unidades)
    #   com vírgula (1,5)           -> unidade de venda do produto (ex.: kg)
    LIMITE_GRAMAS_G: int = 100
    # Para produto vendido por peso (kg/fração) pedido por UNIDADE, estima-se o
    # preço pelo peso médio de 1 unidade. Override por produto em seed.py (peso_medio_g).
    # TODO(confirmar com Eduardo): peso médio real por item; 200 g é só um padrão inicial.
    PESO_MEDIO_UNIDADE_G: int = 200

    # Q18 — partilha quando falta produto: prioriza famílias com gestantes/filhos.
    REGRA_PARTILHA: str = "PRIORIDADE_FLAG"  # usa Cliente.prioridade; v1 só sinaliza shortfall

    # Q19/Q20 — controle de pagamento (a dor central).
    CONTROLE_PAGAMENTO: str = "MANUAL"  # flag pago + comprovante_ref

    # Q8 — cliente não identificado: não descarta, vira pendência.
    CLIENTE_DESCONHECIDO: str = "PENDENTE"

    # Q4 — controla margem (comissão 10-20% parceiro local / markup 40-50% demais).
    CONTROLAR_MARGEM: bool = True
    COMISSAO_PCT: Decimal = Decimal("0.15")  # comissão média nos parceiros locais (Q4: 10-20%)

    # Q5 — dúzia padrão.
    DUZIA: int = 12

    # Q17 — folga na compra: ~10% nos itens por kg, ~5% nos de maço/unidade/bandeja.
    FOLGA_KG_PCT: Decimal = Decimal("0.10")
    FOLGA_OUTROS_PCT: Decimal = Decimal("0.05")

    # Q6/Q7/Q11/Q13 — localidades válidas (forma normalizada, sem acento, maiúscula).
    LOCALIDADES = ["JERI", "JIJOCA", "PREA", "BARRINHA", "ACARAU", "SOBRAL"]

    # Q6/Q11 — dois números. Acaraú está no grupo do Preá (número central), não no de Sobral.
    ORIGENS = {
        "numero-central": ["JERI", "JIJOCA", "PREA", "BARRINHA", "ACARAU"],
        "numero-sobral": ["SOBRAL"],
    }

    # Q9 — prazo/entrega padrão (configuráveis por ciclo).
    PRAZO_PADRAO = "domingo 22:59"
    ENTREGA_PADRAO = "terça"

    # Fase 3b — IA de normalização (só para linhas que o parser já marcou pendente).
    # Modelo configurável por env (IA_MODELO). Opus é o padrão; para volume alto e
    # custo menor nesta tarefa simples de classificação, dá para trocar por
    # claude-haiku-4-5 ou claude-sonnet-5 sem mudar código. A chave vem de
    # ANTHROPIC_API_KEY; sem ela a IA fica desligada e o item segue pendente como hoje.
    import os as _os
    IA_MODELO: str = _os.getenv("IA_MODELO", "claude-opus-4-8")
    IA_LIGADA: bool = bool(_os.getenv("ANTHROPIC_API_KEY"))


settings = Settings()
