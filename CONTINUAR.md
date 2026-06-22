# Continuação do projeto — Coletivo OM (handoff)

Este projeto foi construído numa sessão do Claude Code e está pronto para continuar em outra
conta. Tudo que você precisa está aqui dentro. Comece lendo este arquivo.

## O que é

Sistema para o **Eduardo Orgânicos / Coletivo OM** (revenda de orgânicos e produtos de
pequenos produtores no litoral do Ceará — Jericoacoara e região). Tira da mão dele as
**6–8 horas por ciclo** de copiar, colar e contar pedidos do WhatsApp. Ele cola os pedidos
como já chegam; o sistema **normaliza, totaliza, separa por referência e fecha as contas**.

## Como rodar (do zero)

```bash
cd cowork
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m pytest -q                # 10 testes — devem passar antes de tudo
uvicorn app.main:app --reload      # abre em http://127.0.0.1:8000
```

O banco `coletivo_om.db` (SQLite) é criado e populado no primeiro start. Para zerar: apague
esse arquivo. Não está incluído no zip de propósito (é regenerável).

## Estado atual (o que JÁ funciona)

- **Colar lote de pedidos** (form ou JSON; aceita texto em bloco).
- **Parser** (`app/parser.py`, sem LLM, determinístico): segmenta por cliente, extrai
  localidade do nome do contato, reconhece apelidos, frações por peso (800g brócolis → 2
  porções de 400g), g→kg, quantidades por extenso ("meia dúzia"), e arredondamento monetário.
- **Ambiguidade**: "mel"/"óleo de coco" (vários tamanhos/tipos) viram pendência com as
  opções; "óleo de coco 500ml" desambigua sozinho; "manga" (fruta, fora do catálogo) NÃO
  casa com "Molho de Manga".
- **Totais por produto**, **margem prevista** (markup nos próprios + comissão ~15% nos
  parceiros locais), **lista de compra com folga** (10% kg / 5% maço-un-bandeja).
- **Separação por produto** e **rota de entrega por referência** (não por rua): localidade →
  rota/ponto de referência → cliente, com complemento e link de mapa (pin do WhatsApp ou
  Plus Code).
- **Contas**: total por cliente, marcar pago + ref. comprovante, e **texto pronto pro
  WhatsApp** (formato BR).
- **Pendências** (não reconhecido / fora do ciclo / ambíguo / cliente não identificado) numa
  seção à parte, sem travar o cálculo dos confirmados.
- **Cadastro de clientes** com importação por **CSV/Excel** (aba Clientes) + modelo para baixar.
- Re-colar o pedido de um cliente no ciclo **atualiza** (não duplica).

## Dados reais já carregados (`app/seed.py`)

- **80 produtos** da tabela de preços do Eduardo (custo + venda; unidades kg/maço/un/frações
  300-400-500g/bandeja).
- **56 extras** de 5 parceiros (OM, Impari, Papoula, Wild Flora, Gnocchi do Danilão), com
  origem e preço de comissão.
- **Apelidos** reais (jerimum→abóbora, mandioca→macaxeira, funcho→erva doce…).
- **Clientes e rotas são EXEMPLO** — a lista real do Eduardo entra pela importação CSV/Excel.

## Decisões de negócio (de onde vieram)

Estão em `app/config.py`, cada chave ligada a uma pergunta do questionário do Eduardo. Resumo
das principais e da especificação completa: ver `PROMPT_INICIAL.md` e `docs/CONTEXTO_MEMORIA.md`.

- Conta = soma de quantidade × preço de venda (sem taxa de entrega — é contribuição voluntária).
- Arredondamento de fração = peso mais próximo (NEAREST).
- Margem: markup nos produtos próprios; comissão média 15% nos parceiros locais.
- Dois números de WhatsApp; Acaraú está no número central (grupo do Preá).
- Endereço por referência + pin, nunca por rua/número.

## O que falta / próximos passos sugeridos

1. **Lista real de clientes** do Eduardo (importar CSV/Excel) e preencher os **pins** de
   localização.
2. **Resolver pendência na tela** (hoje: re-colar o pedido corrigido; falta um botão para
   escolher a variação ambígua e corrigir o item direto).
3. **Fase 2 — compra & dinheiro**: ordem de compra agregada por produtor; repasse aos
   parceiros por comissão; partilha assistida com prioridade (gestantes/filhos).
4. **Fase 3 — WhatsApp**: Cloud API oficial para recebimento 1-a-1 (ver `docs/whatsapp.md`).
   Porta `MessageSource` já existe em `app/whatsapp.py` (stub).
5. Margem exata por parceiro (hoje usa 15% médio) se o Eduardo informar custo/% de cada um.

## Mapa dos arquivos

- `app/parser.py` — motor de parsing (puro, testado). O coração.
- `app/seed.py` — catálogo real + extras + apelidos + rotas/clientes de exemplo. **Trocar dados aqui.**
- `app/config.py` — regras de negócio (ligadas ao questionário).
- `app/models.py` — tabelas SQLite (Ciclo, Cliente, PontoReferencia, Pedido, ItemPedido).
- `app/services.py` — liga parser ↔ banco; calcula totais, margem, compra, separação, rota, contas.
- `app/main.py` — API + páginas (FastAPI + Jinja2).
- `app/templates/` — UI (index, ciclo, clientes).
- `app/whatsapp.py` — porta MessageSource (fase 3, stub).
- `tests/` — teste-ouro + pendências + extras/ambiguidade (10 testes).
- `docs/whatsapp.md` — análise dos 3 caminhos de integração WhatsApp.
- `docs/CONTEXTO_MEMORIA.md` — contexto do projeto e respostas do questionário.
- `PROMPT_INICIAL.md` — especificação completa.

## Dica para a nova conta do Claude

Abra a pasta e peça: *"leia CONTINUAR.md e PROMPT_INICIAL.md e rode os testes"*. A partir daí
o Claude tem todo o contexto para continuar.
