# Prompt inicial — Sistema de pedidos do Eduardo Orgânicos (Coletivo OM)

> Cole este conteúdo no Claude Code como especificação inicial do projeto.
> As decisões de negócio já vêm do **questionário respondido pelo Eduardo** (junho/2026).
> Antes de colar, substitua só os dois blocos `⚠️ SUBSTITUIR`: (1) a **lista de produtos do
> ciclo** com preços reais e (2) o **pedido real** do teste-ouro. O resto é autossuficiente.

---

## 1. Contexto

O Eduardo opera o **Coletivo OM**, revenda de orgânicos e produtos de pequenos produtores no
litoral do Ceará (Jericoacoara e região). Clientes mandam pedidos por **WhatsApp** em texto
livre ("colado"), formatos inconsistentes (kg, g, maço, unidade, fração; nomes abreviados;
quantidades por extenso; correções posteriores). Hoje ele processa tudo **à mão**:
**6 a 8 horas por ciclo** copiando, colando, contando, separando e fechando contas.

**Onde mais dói (palavras dele):**
- "Automatizar primeiro: a **coleta** e/ou a **totalização** dos pedidos." (Q26)
- "Mais erros acontecem na **separação dos pedidos**." (Q27)
- "95% pagam por Pix **depois** de receber. **Perdemos muito tempo** para calcular, corrigir
  e enviar as contas." (Q19) — "Tenho **muita dificuldade** em controlar quem pagou. Há
  muitas contas não pagas. Confiro olhando mensagens atrás de comprovante." (Q20)

**Objetivo da fase 1:** tirar essas 6–8h da mão dele com um **motor de colagem** que
normaliza, totaliza, **separa** e fecha **conta + controle de pagamento**. Sem risco, sem
depender de integração com WhatsApp.

## 2. Decisões de arquitetura (já fechadas — não renegociar na fase 1)

1. **Motor de colagem primeiro.** Entrada = texto colado (como ele já faz). Saídas:
   (a) pedidos normalizados, (b) totais por produto, (c) **lista de separação** por cliente e
   por localidade, (d) **conta por cliente**, (e) **controle de pago/devendo**. Roda
   independente de qualquer integração.

2. **WhatsApp é fase 3, isolado atrás de um adaptador.** Defina a porta `MessageSource` com
   `PastedTextSource` agora. **Não conecte nada.** São **dois números** (Q6): um para
   Jeri/Jijoca/Preá/Barrinha, outro para Sobral — então a porta é **multi-origem**, e cada
   origem restringe o conjunto de localidades possíveis. Caminho futuro preferido: **Cloud
   API oficial** para o 1‑a‑1; bibliotecas via QR Code ficam fora (risco de ban). Ver §10.

3. **A conta do cliente usa o preço final de venda** (cálculo trivial). A **margem** existe e
   é controlada (Q4: comissão de 10–20% sobre venda nos parceiros locais; markup de 40–50%
   sobre custo nos demais), mas ela alimenta a **ordem de compra** e o **repasse aos
   parceiros** — não a conta do cliente. Por isso o catálogo carrega `custo` e
   `tipo_precificacao`, usados na **fase 2**, não na 1.

4. **Catálogo é por ciclo** (Q1: a lista muda a cada ciclo conforme disponibilidade). O seed
   é o "catálogo do ciclo atual", não uma tabela fixa.

## 3. Stack

- **Python 3.11+**, **FastAPI** (API + páginas Jinja2), **SQLite** via **SQLModel**.
- **Pydantic v2** no domínio do parser. **Decimal** em todo dinheiro e quantidade — nunca `float`.
- **pytest**. O parser **não é liberado** até o teste-ouro do §6 passar.
- **Export para Excel/CSV** (Q24: ele não usa planilha hoje, mas tem familiaridade com Excel)
  — conta, separação e totais exportáveis.
- UI mínima server-rendered: (a) textarea para colar o lote, (b) tabela de pedidos com
  pendências destacadas, (c) totais por produto, (d) separação por localidade, (e) contas com
  botão "marcar pago". Sem framework de frontend.
- Multiusuário leve (Q25: ele + outra pessoa). Sem auth complexa na v1 — basta um campo de
  "operador" por ação. 
- Nada de serviços externos / chaves de API na fase 1.

## 4. Modelo de dados

```
Ciclo
  id: int (pk)
  rotulo: str                  # ex.: "2026-06 quinzena 1"
  prazo: datetime | None       # domingo 22h59 (Q9)
  entrega: date | None         # terça (Q9)
  status: enum                 # ABERTO | FECHADO
  frequencia: enum             # QUINZENAL (hoje) | SEMANAL (meta) — Q12

Produto                        # lista mestra — hoje só "na cabeça dele" (Q5)
  id: int (pk)
  nome_canonico: str
  aliases: list[str]
  categoria: enum              # PERECIVEL | NAO_PERECIVEL | PARCEIRO_LOCAL
  origem: str | None           # produtor/fornecedor (Q2: ~30; alguns fixos, outros não)
  unidade_venda: enum          # KG | MACO | UNIDADE | FRACAO
  peso_fracao_g: int | None    # p/ FRACAO baseada em peso médio (brócolis, couve-flor) — Q5
  preco_venda: Decimal         # preço final por unidade_venda
  # margem — usada na FASE 2 (ordem de compra / repasse), não na conta do cliente:
  tipo_precificacao: enum      # MARKUP (custo+40-50%) | COMISSAO (10-20% s/ venda) — Q4
  custo: Decimal | None
  margem_pct: Decimal | None
  ativo: bool = True

ItemCatalogoCiclo              # disponibilidade/preço de um produto NAQUELE ciclo (Q1)
  ciclo_id: fk; produto_id: fk; disponivel: bool; preco_venda: Decimal; folga_pct: Decimal | None

Cliente
  id: int (pk)
  nome: str
  localidade: enum | None      # JERI | JIJOCA | PREA | BARRINHA | SOBRAL | ACARAU (Q7,Q13)
  telefone: str | None
  prioridade: bool = False      # famílias com gestantes/filhos — partilha (Q18)
  # obs: contatos são salvos como "Nome + Localidade" no celular (Q7), ex.: "Christina Jijoca"

Pedido                         # identidade = (ciclo, cliente). Re-colar ATUALIZA, não duplica (Q11)
  id: int (pk); ciclo_id: fk; cliente_id: fk | None
  cliente_texto: str           # identificador cru ("Christina Jijoca")
  origem: str | None           # qual número/origem recebeu (Q6)
  atrasado: bool = False        # chegou após o prazo (Q10)
  status: enum                 # OK | PENDENTE
  pendencias: list[str]
  versao: int                  # incrementa a cada re-colagem/correção (Q11)

ItemPedido
  id: int (pk); pedido_id: fk; produto_id: fk | None
  produto_texto: str; qtd_bruta: str
  qtd_valor: Decimal | None; qtd_unidade_origem: enum | None   # G|KG|MACO|UNIDADE|FRACAO
  qtd_normalizada: Decimal | None    # na unidade_venda do produto
  preco_unit: Decimal | None; subtotal: Decimal | None
  entregue: bool = True              # vira False se indisponível/partilha — sai da conta c/ aviso (Q10,Q18)
  status: enum; pendencias: list[str]

Conta (derivada por ciclo+cliente)
  cliente, ciclo, itens_entregues, total
  pago: bool; pago_em: datetime | None; comprovante_ref: str | None   # dor central (Q20)
```

## 5. Motor de parsing (construa e teste ISTO primeiro)

Pipeline determinístico, sem LLM. Cada etapa é função pura testável.

1. **Segmentar o lote em pedidos.** Um pedido começa num identificador de cliente ou num
   separador (linha em branco dupla, `---`, nome seguido de `:`). Ruído (saudações,
   "obrigado", endereço sem item) é anexado como ignorado.

2. **Identificar cliente + localidade.** O identificador costuma ser **"Nome + Localidade"**
   (Q7): separe o sufixo de localidade conhecido (`JERI|JIJOCA|PREÁ|BARRINHA|SOBRAL|ACARAÚ`,
   normalizando acento) → preenche `cliente.localidade`. Casa o nome contra `Cliente`
   (normalizado). Sem match → `cliente_id=None`, pendência `CLIENTE_NAO_IDENTIFICADO`, mas o
   pedido **continua**. Se a origem for o número do Sobral, restrinja a localidade a SOBRAL.

3. **Extrair itens.** Separar **quantidade** de **produto** por item:
   - Números: `800g`, `0,3kg`, `1.5 kg`, `2 maços`, `3 un`, `meia`/`meio` (=0,5), `dúzia` (=12).
   - Por extenso: `dois`, `uma`, `meia dúzia`.
   - Sem quantidade → assume `1` da `unidade_venda` + pendência `QTD_ASSUMIDA` (config Q2).

4. **Resolver produto** contra `nome_canonico`+`aliases` (normalizados). Sem match →
   `produto_id=None`, pendência `PRODUTO_NAO_RECONHECIDO`. Se reconhecido mas
   `ItemCatalogoCiclo.disponivel=False` → pendência `PRODUTO_FORA_DO_CICLO` (avisar na conta —
   Q10). Levenshtein ≤1–2 só **sugere**, nunca casa automático abaixo do limiar.

5. **Normalizar unidade** para a `unidade_venda` do produto:
   - **KG**: g→kg (`300g → 0,3 kg`).
   - **FRACAO** com `peso_fracao_g` (brócolis, couve-flor — Q5): peso→frações
     (`800g`, fração de 400g → `2`). Divisão não inteira → `ARREDONDAMENTO_FRACAO` (config Q1)
     + pendência `FRACAO_PARCIAL`.
   - **MACO** / **UNIDADE**: direto. Unidade incompatível → `UNIDADE_INCOMPATIVEL`, sem chute.

6. **Calcular** `subtotal = qtd_normalizada × preco_venda` (snapshot do preço do ciclo).

7. **Totalizar** por produto (lote) e montar **separação** (por localidade → por cliente →
   itens) e **conta** por cliente. Itens com `entregue=False` saem da conta com aviso.

**Regra de ouro:** na dúvida, **pendência, não palpite**. Toda pendência = código legível +
texto cru preservado, resolvível em 1 clique na UI. **Re-colar o pedido de um cliente no mesmo
ciclo atualiza** o pedido existente (nova `versao`), nunca duplica (Q11).

## 6. Teste-ouro obrigatório (parser não é liberado até passar)

`tests/test_parser_ouro.py`. **⚠️ SUBSTITUIR** `ENTRADA` pelo pedido real do Eduardo e ajustar
`ESPERADO` linha a linha. O exemplo é auto-consistente com o seed do §8 e exercita: sufixo de
localidade no nome, fração por peso (brócolis), g→kg (repolho), por extenso, e alias.

```python
ENTRADA = """
Christina Jijoca
800g de brócolis
300g de repolho
2 maços de couve
1,5 kg de tomate

Adriano Jeri
meia dúzia de ovos
dois maços de alface
brocoli 400g
"""

ESPERADO = [
  # cliente, localidade, produto, qtd_bruta, qtd_normalizada, unidade_venda, status
  ("Christina", "JIJOCA", "Brócolis", "800g",        Decimal("2"),   "FRACAO", "OK"),  # 800/400
  ("Christina", "JIJOCA", "Repolho",  "300g",        Decimal("0.3"), "KG",     "OK"),  # 300g=0,3kg
  ("Christina", "JIJOCA", "Couve",    "2 maços",     Decimal("2"),   "MACO",   "OK"),
  ("Christina", "JIJOCA", "Tomate",   "1,5 kg",      Decimal("1.5"), "KG",     "OK"),
  ("Adriano",   "JERI",   "Ovos",     "meia dúzia",  Decimal("6"),   "UNIDADE","OK"),  # dúzia=12
  ("Adriano",   "JERI",   "Alface",   "dois maços",  Decimal("2"),   "MACO",   "OK"),
  ("Adriano",   "JERI",   "Brócolis", "brocoli 400g",Decimal("1"),   "FRACAO", "OK"),  # alias
]
```

Verificar: 2 clientes, **localidade extraída do nome** (Jijoca/Jeri), fração por peso, g→kg,
"por extenso", alias. Inclua um segundo teste com **pendências**: produto fora do ciclo,
produto desconhecido e cliente desconhecido.

## 7. Regras de negócio — RESPOSTAS DO EDUARDO → configuração

As respostas do questionário viram `config.py` (`Settings`). Onde ele foi claro, o padrão já
é a decisão dele; onde ainda há ambiguidade fina, mantive `# TODO(confirmar)`.

| Tema | Resposta do Eduardo | Config | Valor v1 |
|------|---------------------|--------|----------|
| Fração parcial (Q1/Q5) | Frações por peso médio existem (brócolis, couve-flor) | `ARREDONDAMENTO_FRACAO` | `NEAREST` (mais próximo) + `FRACAO_PARCIAL` — `# TODO(confirmar ceil/floor)` |
| Qtd ausente (Q11) | Correções são comuns | `QTD_PADRAO_AUSENTE` | `1` + `QTD_ASSUMIDA` |
| Partilha (Q18) | Manda menos e **prioriza gestantes/filhos** | `REGRA_PARTILHA` | `PRIORIDADE_FLAG` (usa `Cliente.prioridade`); v1 só sinaliza shortfall, corte manual |
| Pagamento (Q19/Q20) | 95% Pix pós-entrega; controle é a dor | `CONTROLE_PAGAMENTO` | `MANUAL` (flag `pago`+`comprovante_ref`) — prioridade ALTA |
| Cliente não id. (Q8) | Sempre pede nome+endereço | `CLIENTE_DESCONHECIDO` | `PENDENTE` (não descarta) |
| Margem (Q4) | Comissão 10–20% (parceiro local) / markup 40–50% (demais) | `CONTROLAR_MARGEM` | `True`, mas só na **fase 2** (compra/repasse); conta usa preço de venda |
| Dúzia / fração (Q5) | Dúzia padrão; frações por peso médio | `DUZIA=12` | — |
| Compra c/ folga (Q15) | Total + **5–10%** em perecíveis; não-perecíveis em volume | `FOLGA_PERECIVEL_PCT` | `0.08` (8%) — usado na fase 2 |
| Prazo/entrega (Q9) | Domingo 22h59 / terça (às vezes quarta), fixos | `PRAZO`, `ENTREGA` | configuráveis por ciclo |
| Atraso (Q10) | Às vezes inclui; avisa | `PEDIDO_ATRASADO` | marca `atrasado=True`, não bloqueia |

## 8. Seed (catálogo do ciclo atual)

**⚠️ SUBSTITUIR** preços e a lista exata pela tabela real do ciclo. Produtos e categorias
abaixo refletem o que o Eduardo descreveu (Q3/Q5). Deixei **alguns itens de outras origens
indisponíveis** no ciclo para exercitar `PRODUTO_FORA_DO_CICLO`.

```python
PRODUTOS_SEED = [
  # nome, aliases, categoria, unidade, peso_fracao_g, preco_venda, tipo_precificacao
  ("Brócolis",   ["brocoli","brócoli","brocolis"], "PERECIVEL", "FRACAO",  400, "9.00", "MARKUP"),
  ("Couve-flor", ["couve flor","couveflor"],       "PERECIVEL", "FRACAO",  500, "10.00","MARKUP"),
  ("Repolho",    ["repolho"],                       "PERECIVEL", "KG",     None, "6.00", "MARKUP"),
  ("Cenoura",    ["cenoura","cenouras"],            "PERECIVEL", "FRACAO",  500, "5.00", "MARKUP"),
  ("Chuchu",     ["chuchu"],                        "PERECIVEL", "FRACAO",  500, "4.00", "MARKUP"),
  ("Couve",      ["couve","couve manteiga"],        "PERECIVEL", "MACO",   None, "4.00", "MARKUP"),
  ("Alface",     ["alface","alfaces"],              "PERECIVEL", "MACO",   None, "3.50", "MARKUP"),
  ("Tomate",     ["tomate","tomates"],              "PERECIVEL", "KG",     None, "8.50", "MARKUP"),
  ("Ovos",       ["ovo","ovos"],                    "PARCEIRO_LOCAL","UNIDADE",None,"1.20","COMISSAO"),
  ("Pães",       ["pao","pão","paes","pães"],       "PARCEIRO_LOCAL","UNIDADE",None,"12.00","COMISSAO"),
  ("Açaí",       ["acai","açai","açaí"],            "NAO_PERECIVEL", "KG", None, "30.00","MARKUP"),
  ("Óleo de coco",["oleo de coco","óleo de coco"],  "NAO_PERECIVEL", "UNIDADE",None,"35.00","MARKUP"),
]

# itens disponíveis NESTE ciclo (resto fica PRODUTO_FORA_DO_CICLO):
DISPONIVEIS_NO_CICLO = ["Brócolis","Couve-flor","Repolho","Cenoura","Chuchu","Couve",
                        "Alface","Tomate","Ovos"]   # Pães/Açaí/Óleo de coco fora deste ciclo

CLIENTES_SEED = [   # salvos como "Nome Localidade" (Q7)
  ("Christina", "JIJOCA", False), ("Adriano", "JERI", False),
  ("Elaine", "BARRINHA", True),   # prioridade (gestante/filhos) — Q18
]
```

Localidades válidas: `JERI, JIJOCA, PREA, BARRINHA, SOBRAL, ACARAU`. Volume esperado por ciclo
(Q13): Jeri 20–30, Jijoca 5, Preá 30–50, Barrinha 5, Acaraú 5, Sobral 30.

## 9. Saídas da fase 1 (o que o sistema entrega ao colar um lote)

1. **Pedidos normalizados** com pendências destacadas e resolução em 1 clique.
2. **Totais por produto** no ciclo (base da futura ordem de compra).
3. **Lista de separação** por localidade → cliente → itens (onde ele mais erra — Q27),
   exportável e em formato imprimível para o dia da separação.
4. **Conta por cliente** (texto pronto para enviar no WhatsApp + export).
5. **Painel de pagamento**: pago / devendo por cliente e ciclo, com `comprovante_ref` (Q20).

## 10. `docs/whatsapp.md` (criar, NÃO implementar)

Documentar os três caminhos e por que a fase 1 não depende de nenhum:
- **Cloud API oficial (Meta):** sem risco de ban; cobre bem o **1‑a‑1** nos dois números (Q6).
  Suporta grupos com ressalvas (templates aprovados à parte, sem botões); postar nos grupos de
  localidade existentes é **incerto** e precisa de teste. **Caminho preferido** da fase 3.
- **Não oficiais** (Baileys/whatsapp-web.js/Evolution, pareiam por **QR Code**): leem/escrevem
  grupos existentes, mas **violam ToS** e podem **banir** — fora.
- **Teste:** se exige QR Code, é não oficial → não usar.

Deixe `MessageSource` definida (multi-origem) e `WhatsAppCloudSource` como stub
`NotImplementedError`.

## 11. Roteiro de construção (nesta ordem)

1. Modelos (§4) + SQLite + seed (§8) com Ciclo + ItemCatalogoCiclo.
2. **Parser (§5) + teste-ouro (§6). NÃO avançar enquanto não passar.**
3. `config.py` (§7) com os valores do questionário.
4. Aplicação: colar lote → criar/atualizar `Pedido` por (ciclo, cliente) → parser → persistir
   → totais + separação + conta + pagamento.
5. UI mínima (textarea, pendências, totais, separação por localidade, contas, "marcar pago") +
   export Excel/CSV.
6. `docs/whatsapp.md` + porta `MessageSource` multi-origem + stub.
7. README: como rodar, trocar o catálogo do ciclo, e as poucas decisões finas em aberto (§7).

### Fases seguintes (fora da fase 1, já modeladas)
- **Fase 2 — compra & dinheiro:** ordem de compra agregada por produto/produtor com folga
  (Q15), e repasse aos parceiros locais via comissão / margem (Q4). Partilha assistida com
  priorização (Q18).
- **Fase 3 — WhatsApp:** Cloud API oficial para recebimento 1‑a‑1 nos dois números.

## 12. Critérios de pronto da fase 1

- Colar um lote real e obter, sem trabalho manual: pedidos normalizados, totais, **separação
  por localidade**, conta por cliente e **controle de pago/devendo**.
- Teste-ouro verde + teste de pendências verde.
- Re-colar o pedido de um cliente **atualiza** (não duplica).
- Zero dependência de WhatsApp para operar. Trocar catálogo = editar o ciclo; mudar regra =
  editar `config.py`.
