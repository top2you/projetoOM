# Coletivo OM — Sistema de pedidos do Eduardo (protótipo, fase 1)

Tira da mão do Eduardo as **6–8h por ciclo** de copiar, colar e contar pedidos. Ele cola os
pedidos como já chegam no WhatsApp; o sistema **normaliza, totaliza, separa por localidade e
fecha as contas** (com controle de pago/devendo). Sem dependência de WhatsApp.

## Como rodar

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install fastapi "uvicorn[standard]" sqlmodel jinja2 python-multipart openpyxl pytest

# testes (o parser não é "liberado" sem o teste-ouro verde)
python -m pytest -q

# subir a aplicação
uvicorn app.main:app --reload
# abrir http://127.0.0.1:8000
```

O banco `coletivo_om.db` (SQLite) é criado e populado no primeiro start.
Para zerar: apague o arquivo `coletivo_om.db`.

## Fluxo de uso
1. Na página inicial, cole o lote de pedidos e escolha a origem (número central / Sobral).
2. Em **Ver ciclo** você encontra:
   - **Totais por produto** (base da compra) — exportável em CSV;
   - **Separação por localidade** — onde o Eduardo mais erra hoje (Q27);
   - **Contas e pagamento** — total por cliente, marcar pago + ref. do comprovante (Q19/Q20).
3. Re-colar o pedido de um cliente no mesmo ciclo **atualiza** (nova versão), não duplica (Q11).

## Onde mexer
- **Catálogo do ciclo + preços + clientes:** `app/seed.py` (⚠️ trocar pelos dados reais).
- **Regras de negócio** (arredondamento, qtd padrão, dúzia, folga, localidades): `app/config.py`.
  Cada chave aponta para a pergunta do questionário que a definiu.
- **Motor de parsing:** `app/parser.py` (funções puras, testadas em `tests/`).

## Decisões de arquitetura
- **Motor de colagem primeiro**; WhatsApp é fase 3, isolado atrás de `MessageSource`
  (`app/whatsapp.py`). Ver `docs/whatsapp.md`.
- **Conta do cliente usa preço final de venda** (cálculo trivial). Margem (comissão 10–20%
  parceiro local / markup 40–50% demais, Q4) está modelada para a **fase 2** (ordem de compra
  e repasse), não entra na conta.
- **Decimal** em todo dinheiro/quantidade — nunca float.

## Especificação completa
Ver `PROMPT_INICIAL.md` — contexto, modelo de dados, regras derivadas do questionário,
roteiro e fases seguintes.

## Pendências para o Eduardo confirmar
- **Arredondamento de fração** (`config.ARREDONDAMENTO_FRACAO`): ex.: 900g de brócolis com
  fração de 400g = 2,25. Hoje arredonda para o mais próximo (2). Confirmar se prefere para
  cima, para baixo ou perguntar.
- **Lista real de produtos e preços do ciclo** (hoje há um seed de exemplo).

## Fases seguintes (já modeladas)
- **Fase 2 — compra & dinheiro:** ordem de compra agregada por produtor com folga de 5–10%
  em perecíveis (Q15); repasse aos parceiros via comissão/margem (Q4); partilha assistida com
  priorização de gestantes/filhos (Q18).
- **Fase 3 — WhatsApp:** Cloud API oficial para recebimento 1‑a‑1 nos dois números (Q6).
```
