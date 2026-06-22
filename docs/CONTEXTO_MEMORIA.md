---
name: projeto-coletivo-om
description: "Protótipo do sistema de pedidos do Eduardo (Coletivo OM, orgânicos no Ceará)"
metadata: 
  node_type: memory
  type: project
  originSessionId: 8967eac3-04d7-4551-80a3-29bab4b27d28
---

Sistema para o **Eduardo Orgânicos / Coletivo OM** (revenda de orgânicos em Jericoacoara/CE).
Tira as 6–8h/ciclo de copiar-colar-contar pedidos do WhatsApp. Em `~/Documents/Claude/cowork`.

**Arquitetura decidida (jun/2026):** motor de colagem primeiro (Eduardo cola o texto, sistema
normaliza/totaliza/separa/fecha contas); WhatsApp é fase 3 isolada atrás de `MessageSource`
(preferir Cloud API oficial; nada de QR Code não oficial por risco de ban). Conta usa preço
final de venda; margem (comissão 10–20% parceiro local / markup 40–50% demais, Q4) fica p/ fase 2.

**Stack:** FastAPI + SQLite (SQLModel) + Jinja2, Python 3.9, venv em `.venv`. Rodar:
`source .venv/bin/activate && uvicorn app.main:app` → http://127.0.0.1:8000. Parser puro e
testado (`app/parser.py`, 10 testes em `tests/`). Regras em `app/config.py` ligadas às
perguntas do questionário. Spec em `PROMPT_INICIAL.md`.

**Dados reais carregados** (`app/seed.py`): 80 produtos da "Tabela de produtos e preços.xlsx"
(custo+venda, frações 300/400/500g, bandeja) + 56 extras de parceiros locais da "Lista
produtos extras.xlsx" (abas OM/Impari/Papoula/Wild Flora/Gnocchi; comissão, com origem).
Apelidos da pergunta 3. Clientes ainda EXEMPLO (lista real do Eduardo virá).

**Funciona hoje:** colar lote → normaliza (apelidos, frações, g→kg, por extenso) → totais,
margem prevista (markup+comissão 15%), lista de compra c/ folga (10% kg/5% resto), separação
por produto, rota de entrega por referência c/ link de mapa, contas + pago/devendo + texto
pronto p/ WhatsApp. Pendências (não reconhecido / fora do ciclo / **ambíguo com opções**)
ficam numa seção à parte sem travar o cálculo (Q14). Importar clientes por CSV/Excel.
Endereçamento por REFERÊNCIA (não rua): rota + complemento + pin do WhatsApp/Plus Code.

**Pendências p/ o Eduardo:** (1) lista real de produtos+preços do ciclo; (2) regra de
arredondamento de fração (`ARREDONDAMENTO_FRACAO`, hoje NEAREST). Maior dor dele: separação
(Q27) e controle de pagamento (Q19/Q20) — ambos já no protótipo.
