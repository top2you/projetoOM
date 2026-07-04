"""API + UI do protótipo (FastAPI + Jinja2 + SQLite)."""
from __future__ import annotations

import csv
import io
import os
import threading
import time
import urllib.request
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, Form, Request, Depends
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import SQLModel, Session, create_engine, select

from . import services, whatsapp
from .models import Ciclo, Pedido

# WhatsApp Cloud API (fase 3a) — ver docs/whatsapp.md. Sem essas variáveis o
# webhook fica inerte (verificação e assinatura sempre falham).
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
WHATSAPP_PHONE_ID_CENTRAL = os.getenv("WHATSAPP_PHONE_ID_CENTRAL", "")
WHATSAPP_PHONE_ID_SOBRAL = os.getenv("WHATSAPP_PHONE_ID_SOBRAL", "")

BASE = Path(__file__).resolve().parent
# DATA_DIR permite apontar o banco para um disco persistente em produção (Render/HF).
# Sem a variável, fica na raiz do projeto (comportamento local de sempre).
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE.parent)))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "coletivo_om.db"
engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
templates = Jinja2Templates(directory=str(BASE / "templates"))

app = FastAPI(title="Coletivo OM — Pedidos")


def get_session():
    with Session(engine) as session:
        yield session


def _keep_warm(url: str, intervalo: int = 600):
    """Auto-ping: o app chama a própria URL pública a cada 10 min. Esse tráfego de
    entrada reseta o timer de ociosidade do Render (free dorme após ~15 min), então
    o site não dorme enquanto estiver no ar — sem serviço externo nem cadastro.
    Limitação: se a instância for reiniciada/derrubada sem tráfego, o auto-ping não
    consegue se acordar sozinho; o 1º visitante ainda paga um cold start e depois fica quente."""
    while True:
        time.sleep(intervalo)
        try:
            urllib.request.urlopen(url.rstrip("/") + "/", timeout=30).read(1)
        except Exception:
            pass


@app.on_event("startup")
def on_startup():
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        services.garantir_seed(s)
    # RENDER_EXTERNAL_URL é injetada automaticamente pelo Render. Local fica vazia → não roda.
    url = os.getenv("RENDER_EXTERNAL_URL")
    if url:
        threading.Thread(target=_keep_warm, args=(url,), daemon=True).start()


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, Decimal):
        return f"{v:.2f}".rstrip("0").rstrip(".") if v == v.to_integral_value() else f"{v:.2f}"
    return str(v)


templates.env.filters["fmt"] = _fmt
templates.env.filters["money"] = lambda v: f"R$ {Decimal(v):.2f}" if v is not None else ""


# --------------------------------------------------------------------------- #
@app.get("/", response_class=HTMLResponse)
def index(request: Request, vazio: int = 0, session: Session = Depends(get_session)):
    ciclo = services.garantir_seed(session)
    return templates.TemplateResponse("index.html", {
        "request": request,
        "ciclo": ciclo,
        "resumo": services.resumo(session, ciclo.id),
        "vazio": vazio,
    })


@app.post("/processar")
async def processar(request: Request, session: Session = Depends(get_session)):
    # aceita form-encoded OU json (o painel de preview pode enviar de formas diferentes)
    texto, origem = "", "numero-central"
    ctype = request.headers.get("content-type", "")
    if "application/json" in ctype:
        data = await request.json() or {}
        texto = (data.get("texto") or "")
        origem = (data.get("origem") or "numero-central")
    else:
        form = await request.form()
        texto = (form.get("texto") or "")
        origem = (form.get("origem") or "numero-central")
    if not texto.strip():
        return RedirectResponse(url="/?vazio=1", status_code=303)
    ciclo = services.garantir_seed(session)
    services.processar_lote(session, ciclo, texto, origem=origem)
    return RedirectResponse(url=f"/ciclo/{ciclo.id}", status_code=303)


@app.get("/ciclo/{ciclo_id}", response_class=HTMLResponse)
def ver_ciclo(ciclo_id: int, request: Request, session: Session = Depends(get_session)):
    ciclo = session.get(Ciclo, ciclo_id)
    contas = services.contas(session, ciclo_id)
    for c in contas:
        c["texto"] = services.texto_conta_whatsapp(c, ciclo)
    return templates.TemplateResponse("ciclo.html", {
        "request": request,
        "ciclo": ciclo,
        "resumo": services.resumo(session, ciclo_id),
        "pendencias": services.pendencias_do_ciclo(session, ciclo_id),
        "totais": services.totais_por_produto(session, ciclo_id),
        "compra": services.lista_de_compra(session, ciclo_id),
        "rota_entrega": services.rota_de_entrega(session, ciclo_id),
        "sep_produto": services.separacao_por_produto(session, ciclo_id),
        "contas": contas,
    })


@app.get("/clientes", response_class=HTMLResponse)
def clientes(request: Request, ok: int = 0, criados: int = -1, atualizados: int = 0,
             erro: str = "", session: Session = Depends(get_session)):
    services.garantir_seed(session)
    return templates.TemplateResponse("clientes.html", {
        "request": request,
        "clientes": services.listar_clientes(session),
        "rotas": services.listar_rotas(session),
        "ok": ok, "criados": criados, "atualizados": atualizados, "erro": erro,
    })


@app.get("/clientes/modelo.csv")
def modelo_clientes():
    return StreamingResponse(
        iter([services.modelo_csv()]), media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=modelo_clientes.csv"},
    )


@app.post("/clientes/importar")
async def importar_clientes(request: Request, session: Session = Depends(get_session)):
    form = await request.form()
    up = form.get("arquivo")
    if up is None or not hasattr(up, "read"):
        return RedirectResponse(url="/clientes?erro=Selecione+um+arquivo", status_code=303)
    content = await up.read()
    res = services.importar_clientes(session, getattr(up, "filename", ""), content)
    if res["erros"]:
        from urllib.parse import quote
        return RedirectResponse(url=f"/clientes?erro={quote(res['erros'][0])}", status_code=303)
    return RedirectResponse(
        url=f"/clientes?criados={res['criados']}&atualizados={res['atualizados']}",
        status_code=303)


@app.post("/cliente/{cliente_id}/cadastro")
async def salvar_cadastro(cliente_id: int, request: Request,
                          session: Session = Depends(get_session)):
    form = await request.form()
    rid = form.get("ponto_referencia_id") or ""
    services.atualizar_cadastro(
        session, cliente_id,
        ponto_referencia_id=int(rid) if rid.isdigit() else None,
        complemento=form.get("complemento", ""),
        localizacao_pin=form.get("localizacao_pin", ""),
        tipo_entrega=form.get("tipo_entrega", "ENTREGA"),
        prioridade=form.get("prioridade") == "on",
        telefone=form.get("telefone", ""),
    )
    return RedirectResponse(url="/clientes?ok=1", status_code=303)


# --------------------------------------------------------------------------- #
# WhatsApp Cloud API — fase 3a (ver docs/whatsapp.md)
# --------------------------------------------------------------------------- #
def _origem_por_phone_id(phone_number_id):
    if phone_number_id and WHATSAPP_PHONE_ID_SOBRAL and phone_number_id == WHATSAPP_PHONE_ID_SOBRAL:
        return "numero-sobral"
    if phone_number_id and WHATSAPP_PHONE_ID_CENTRAL and phone_number_id == WHATSAPP_PHONE_ID_CENTRAL:
        return "numero-central"
    return None


@app.get("/webhook/whatsapp")
def whatsapp_verify(request: Request):
    p = request.query_params
    if (p.get("hub.mode") == "subscribe" and WHATSAPP_VERIFY_TOKEN
            and p.get("hub.verify_token") == WHATSAPP_VERIFY_TOKEN):
        return PlainTextResponse(p.get("hub.challenge", ""))
    return PlainTextResponse("forbidden", status_code=403)


@app.post("/webhook/whatsapp")
async def whatsapp_receive(request: Request, session: Session = Depends(get_session)):
    corpo = await request.body()
    assinatura = request.headers.get("x-hub-signature-256")
    if WHATSAPP_APP_SECRET and not whatsapp.verificar_assinatura(corpo, assinatura, WHATSAPP_APP_SECRET):
        return PlainTextResponse("assinatura invalida", status_code=403)
    payload = await request.json()
    ciclo = services.garantir_seed(session)
    for msg in whatsapp.extrair_mensagens(payload):
        if not msg["telefone"] or not msg["texto"]:
            continue
        origem = _origem_por_phone_id(msg["phone_number_id"])
        cliente = services.encontrar_cliente_por_telefone(session, msg["telefone"])
        services.processar_mensagem_whatsapp(
            session, ciclo, msg["telefone"], msg["texto"], origem, cliente=cliente)
    return PlainTextResponse("ok")


@app.post("/pedido/{pedido_id}/pagar")
async def pagar(pedido_id: int, request: Request, session: Session = Depends(get_session)):
    pago, comprovante = "on", ""
    ctype = request.headers.get("content-type", "")
    if "application/json" in ctype:
        data = await request.json() or {}
        pago = data.get("pago", "on")
        comprovante = data.get("comprovante", "") or ""
    else:
        form = await request.form()
        pago = form.get("pago", "on")
        comprovante = form.get("comprovante", "") or ""
    p = session.get(Pedido, pedido_id)
    services.marcar_pago(session, pedido_id, pago == "on", comprovante)
    return RedirectResponse(url=f"/ciclo/{p.ciclo_id}#conta-{pedido_id}", status_code=303)


@app.post("/item/{item_id}/sugerir")
async def sugerir_item(item_id: int, session: Session = Depends(get_session)):
    """Fase 3b: roda a IA de normalização na linha crua deste item pendente."""
    from .models import ItemPedido
    item = session.get(ItemPedido, item_id)
    services.sugerir_item(session, item_id)
    ciclo_id = session.get(Pedido, item.pedido_id).ciclo_id if item else 1
    return RedirectResponse(url=f"/ciclo/{ciclo_id}#pend-{item_id}", status_code=303)


@app.post("/item/{item_id}/aplicar")
async def aplicar_item(item_id: int, request: Request, session: Session = Depends(get_session)):
    """Confirma um produto canônico para o item (recalcula pelo parser determinístico)."""
    from .models import ItemPedido
    form = await request.form()
    produto = form.get("produto_canonico", "")
    item = session.get(ItemPedido, item_id)
    ciclo_id = session.get(Pedido, item.pedido_id).ciclo_id if item else 1
    if produto:
        services.aplicar_sugestao(session, item_id, produto)
    return RedirectResponse(url=f"/ciclo/{ciclo_id}#pend-{item_id}", status_code=303)


@app.get("/ciclo/{ciclo_id}/export/{tipo}")
def export(ciclo_id: int, tipo: str, session: Session = Depends(get_session)):
    buf = io.StringIO()
    w = csv.writer(buf)
    if tipo == "separacao":
        w.writerow(["localidade", "cliente", "produto", "qtd", "unidade", "pendencia"])
        for loc, pedidos in services.separacao_por_localidade(session, ciclo_id).items():
            for ped, itens in pedidos:
                for it in itens:
                    w.writerow([loc, ped.cliente_nome or ped.cliente_texto,
                                it.produto_nome or it.produto_texto, _fmt(it.qtd_normalizada),
                                it.unidade_venda or "", ";".join(it.pendencias)])
        fname = "separacao.csv"
    elif tipo == "contas":
        w.writerow(["cliente", "localidade", "total", "pago", "comprovante"])
        for c in services.contas(session, ciclo_id):
            p = c["pedido"]
            w.writerow([p.cliente_nome or p.cliente_texto, p.localidade or "",
                        f"{c['total']:.2f}", "sim" if p.pago else "nao", p.comprovante_ref or ""])
        fname = "contas.csv"
    elif tipo == "compra":
        w.writerow(["produto", "unidade", "total_pedido", "folga_%", "total_com_folga"])
        for l in services.lista_de_compra(session, ciclo_id):
            w.writerow([l["produto"], l["unidade"], _fmt(l["qtd"]),
                        f"{(l['folga_pct']*100):.0f}", _fmt(l["com_folga"])])
        fname = "lista_compra.csv"
    else:
        w.writerow(["produto", "qtd", "unidade", "valor"])
        for prod, a in services.totais_por_produto(session, ciclo_id).items():
            w.writerow([prod, _fmt(a["qtd"]), a["unidade"], f"{a['valor']:.2f}"])
        fname = "totais.csv"
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
