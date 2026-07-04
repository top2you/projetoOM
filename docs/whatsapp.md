# Integração com WhatsApp — análise e decisão (FASE 3, não implementada)

A fase 1 **não depende** de WhatsApp: o Eduardo cola os pedidos e o sistema faz o resto.
Esta nota documenta os caminhos para, na fase 3, capturar pedidos automaticamente.

## Contexto da operação (questionário, Q6)
São **dois números**:
- um para **Jeri, Jijoca, Preá, Barrinha** (e Acaraú);
- outro para **Sobral**.

Cada número (origem) restringe o conjunto de localidades possíveis. Por isso a porta
`MessageSource` (em `app/whatsapp.py`) é **multi-origem**.

## Os três caminhos

### 1. Cloud API oficial (Meta) — **caminho preferido**
- **Sem risco de banimento.** É o canal oficial para empresas.
- Cobre muito bem o **recebimento 1‑a‑1**, que é exatamente como os pedidos chegam aos dois
  números centrais.
- Suporta grupos recentemente, mas com ressalvas: templates de grupo aprovados à parte, sem
  botões/elementos interativos, foco em grupos sob o número de negócio. **Postar a lista de
  ofertas nos grupos de localidade já existentes por essa via é incerto** e precisa de teste.
- Requer: conta WhatsApp Business, número dedicado, app na Meta, webhook público (HTTPS).

### 2. Bibliotecas/serviços não oficiais — **fora**
- Baileys, whatsapp-web.js, Evolution API e afins pareiam por **QR Code** (protocolo de
  engenharia reversa).
- Conseguem ler/escrever em grupos existentes, mas **violam os Termos de Serviço** e podem
  **banir a conta**. Para um negócio que vive do WhatsApp, perder o número paralisa tudo.

### 3. Teste prático
Se a ferramenta exige **escanear um QR Code** para conectar, é não oficial → **não usar**.

## Fase 3a — implementada (jun/2026)

Webhook único em `/webhook/whatsapp` (`app/main.py`), que recebe mensagens dos dois
números via a mesma URL — a origem (central vs. Sobral) é resolvida pelo
`phone_number_id` de cada número, não pela URL.

- **Identificação do cliente é pelo telefone**, não pelo nome digitado: elimina a
  maior causa de pendência hoje ("cliente não identificado"). Precisa que o
  cadastro tenha o campo `telefone` preenchido (import CSV/Excel ou tela de
  Clientes) — sem isso não há o que casar.
- Telefone sem cadastro correspondente **não é descartado** (Q8): vira um pedido
  pendente identificado por `WhatsApp <telefone>`, para alguém vincular ao
  cadastro certo depois.
- Cada mensagem nova do mesmo cliente **acumula** com as anteriores no ciclo
  aberto e reprocessa tudo pelo parser determinístico (Q11: acumula, não
  duplica) — o cliente pode mandar os itens em várias mensagens separadas.
- `app/whatsapp.py` só entende o payload da Cloud API (assinatura HMAC do
  webhook + extração de `{telefone, texto, phone_number_id}`); a orquestração
  fica em `services.processar_mensagem_whatsapp`.

Variáveis de ambiente necessárias (ver `DEPLOY.md`):
`WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_PHONE_ID_CENTRAL`,
`WHATSAPP_PHONE_ID_SOBRAL`. Sem elas o webhook fica de pé mas inerte (a
verificação da Meta e a checagem de assinatura sempre falham).

Passos que faltam para ligar de verdade (fora do escopo desta fase, exigem
conta configurada na Meta): criar o app WhatsApp Business, gerar o App Secret e
o token de verificação, configurar a URL do webhook no painel da Meta, e
mandar mensagens de saída (confirmação, correção via IA) — isso é a fase 3b.

## Fase 3b — IA de normalização (implementada)

IA só entra nas linhas que o parser já marcou pendente (produto não
reconhecido/ambíguo, unidade incompatível). Ela nunca inventa produto nem preço:
recebe a linha crua + a lista de produtos do catálogo real e só pode devolver

- `RESOLVIDO` — 1 produto canônico que **existe** no catálogo;
- `PERGUNTAR` — uma pergunta curta pro cliente; ou
- `SEM_SUGESTAO` — desiste (fica a pendência de hoje).

Toda resposta é **validada contra o catálogo** antes de sair (`app/ia.py`,
`_validar`): um `produto_sugerido` que não casa com nenhum canônico é rebaixado
para `SEM_SUGESTAO`. O cálculo de quantidade/preço continua 100% no parser
determinístico — ao aplicar a sugestão, `services.aplicar_sugestao` recomputa via
`normalize_unit`, nunca pela IA.

Arquitetura em porta: a IA fica atrás do `Protocol` `Normalizador`. Em produção
usa `NormalizadorClaude` (Anthropic Messages API + Structured Outputs) se houver
`ANTHROPIC_API_KEY`; sem chave cai no `NormalizadorFake` determinístico (casamento
por catálogo + typos comuns), que também é o duplo usado nos testes. Modelo
configurável por `IA_MODELO` (padrão `claude-opus-4-8`; dá para trocar por
`claude-haiku-4-5`/`claude-sonnet-5` para custo menor nesta tarefa de
classificação).

Fluxo hoje (assistência ao operador, verificável sem WhatsApp): na tela do ciclo,
cada item pendente ganha um botão **🤖 Sugerir com IA**; a sugestão aparece com um
botão **Aplicar** que confirma o produto e recalcula. O mesmo motor alimenta,
quando o WhatsApp estiver ligado, a confirmação ida-e-volta com o cliente antes
de gravar.

Fontes consultadas (jun/2026):
- developers.facebook.com — WhatsApp groups messaging
- botpenguin.com — WhatsApp API for group chat
- relatos de banimento por uso não oficial (Baileys / whatsmeow)
