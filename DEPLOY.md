# Colocar o protótipo online (Render — grátis)

Objetivo: gerar uma URL pública (ex.: `https://coletivo-om.onrender.com`) para o
Eduardo testar e dar feedback, sem precisar do seu Mac ligado.

O repositório já está pronto para deploy: `render.yaml` (Blueprint), `Procfile`,
porta via `$PORT` e banco com caminho configurável (`DATA_DIR`).

## Passo 1 — Subir o código para o GitHub

Crie um repositório vazio em https://github.com/new (ex.: nome `coletivo-om`,
pode ser **Private**). **Não** marque "Add a README". Depois, nesta pasta:

```bash
git remote add origin https://github.com/SEU_USUARIO/coletivo-om.git
git branch -M main
git push -u origin main
```

(O commit inicial já foi feito por mim — falta só apontar o `origin` e dar push.)

## Passo 2 — Criar o serviço no Render

1. Crie conta grátis em https://render.com (pode entrar com o GitHub).
2. **New +** → **Blueprint**.
3. Conecte o repositório `coletivo-om`. O Render lê o `render.yaml` e já preenche
   tudo (build, start, Python 3.12). Clique em **Apply**.
4. Aguarde ~3–5 min o primeiro build. No fim aparece a URL pública.

> Alternativa sem Blueprint: **New +** → **Web Service** → conecte o repo →
> Build: `pip install -r requirements.txt` →
> Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.

## Passo 3 — Mandar para o Eduardo

Envie a URL. O fluxo pra ele testar:
1. Página inicial: colar um lote de pedidos como chegam no WhatsApp.
2. **Ver ciclo**: totais por produto, separação por referência, contas (marcar pago).
3. Aba **Clientes**: importar a lista real por CSV/Excel.

## Atualizar depois do feedback

Cada `git push` na branch `main` faz o Render **re-deployar automaticamente**.

```bash
git add -A && git commit -m "ajuste X" && git push
```

## Webhook do WhatsApp (fase 3a — opcional)

Para receber pedidos direto do WhatsApp (em vez de colar manualmente), configure
no Render (Environment → Environment Variables):

| Variável | De onde vem |
|---|---|
| `WHATSAPP_VERIFY_TOKEN` | Você escolhe — usado só na verificação inicial do webhook na Meta |
| `WHATSAPP_APP_SECRET` | Painel do app na Meta for Developers |
| `WHATSAPP_PHONE_ID_CENTRAL` | `phone_number_id` do número Jeri/Jijoca/Preá/Barrinha/Acaraú |
| `WHATSAPP_PHONE_ID_SOBRAL` | `phone_number_id` do número de Sobral |

Depois, no painel da Meta, configure a URL do webhook como
`https://SEU-APP.onrender.com/webhook/whatsapp` com o mesmo `WHATSAPP_VERIFY_TOKEN`.
Sem essas variáveis, o webhook fica no ar mas não aceita nada (ver `docs/whatsapp.md`).
Cada cliente precisa do `telefone` preenchido no cadastro para ser reconhecido
automaticamente — sem telefone cadastrado, a mensagem ainda vira pedido, só que
pendente até alguém vincular manualmente.

## IA de normalização (fase 3b — opcional)

Para o botão "🤖 Sugerir com IA" nas pendências funcionar de verdade, defina no Render:

| Variável | Valor |
|---|---|
| `ANTHROPIC_API_KEY` | Sua chave da Anthropic (console.anthropic.com). Sem ela, a IA fica desligada e o sistema usa o casamento determinístico de fallback |
| `IA_MODELO` | Opcional. Padrão `claude-opus-4-8`. Para custo menor nesta tarefa simples, `claude-haiku-4-5` |

A IA nunca inventa produto nem preço — só sugere um item do catálogo real, validado
antes de aparecer, e o cálculo segue no parser determinístico (ver `docs/whatsapp.md`).

## Limitações do plano free (importante)

- **Dorme após 15 min ocioso.** O primeiro acesso depois disso leva ~30s para
  acordar; os seguintes são instantâneos. Para feedback informal, tudo bem.
- **Disco efêmero.** A cada redeploy/restart o banco `coletivo_om.db` zera e
  recarrega o seed (catálogo real continua lá; pedidos colados e clientes
  importados na sessão se perdem). Para o Eduardo testar a mecânica, é suficiente.
  Para guardar os dados dele de verdade, adicione um **Disk** pago no Render e
  ajuste `DATA_DIR` para o ponto de montagem (ex.: `/data`).
