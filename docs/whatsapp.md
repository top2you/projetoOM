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

## Plano da fase 3
1. Implementar `WhatsAppCloudSource` (hoje um stub que levanta `NotImplementedError`).
2. Um webhook por origem (número central / Sobral), gravando o texto recebido.
3. Reaproveitar o parser e os serviços já existentes — a captura só substitui o "colar".

Fontes consultadas (jun/2026):
- developers.facebook.com — WhatsApp groups messaging
- botpenguin.com — WhatsApp API for group chat
- relatos de banimento por uso não oficial (Baileys / whatsmeow)
