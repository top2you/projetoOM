"""Camada de aplicação: liga o parser à persistência e calcula as visões
(totais por produto, separação por localidade, contas)."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional

from sqlmodel import Session, select

from .config import settings
from .models import Ciclo, Cliente, Pedido, ItemPedido, PontoReferencia
from .parser import (parse_batch, parse_itens, normalize_unit, ProdutoDef,
                     ParsedOrder, ParsedItem, _CENTAVOS)
from .seed import catalogo_seed, clientes_seed, rotas_seed, clientes_cadastro_seed


# --------------------------------------------------------------------------- #
# Bootstrap
# --------------------------------------------------------------------------- #
def garantir_seed(session: Session) -> Ciclo:
    """Garante um ciclo aberto e os clientes do seed. Devolve o ciclo atual."""
    ciclo = session.exec(select(Ciclo).where(Ciclo.status == "ABERTO")).first()
    if not ciclo:
        ciclo = Ciclo(rotulo="2026-06 quinzena 1", prazo="domingo 22:59", entrega="terça")
        session.add(ciclo)
        session.commit()
        session.refresh(ciclo)
    if not session.exec(select(PontoReferencia)).first():
        for r in rotas_seed():
            session.add(PontoReferencia(localidade=r["localidade"], nome=r["nome"],
                                        aliases=r["aliases"], ordem=r["ordem"]))
        session.commit()
    if not session.exec(select(Cliente)).first():
        rotas = {(r.localidade, r.nome): r.id
                 for r in session.exec(select(PontoReferencia)).all()}
        for c in clientes_cadastro_seed():
            rid = rotas.get((c["localidade"], c["rota"]))
            session.add(Cliente(
                nome=c["nome"], localidade=c["localidade"], prioridade=c["prioridade"],
                ponto_referencia_id=rid, complemento=c["complemento"],
                localizacao_pin=c["pin"] or None, tipo_entrega=c["tipo"],
            ))
        session.commit()
    return ciclo


def maps_link(pin: Optional[str]) -> Optional[str]:
    """Transforma o pin guardado (link do WhatsApp OU Plus Code) num link clicável do Maps."""
    if not pin:
        return None
    p = pin.strip()
    if p.startswith("http://") or p.startswith("https://"):
        return p
    # Plus Code ou texto -> busca no Google Maps
    from urllib.parse import quote
    return f"https://www.google.com/maps/search/?api=1&query={quote(p)}"


# --------------------------------------------------------------------------- #
# Processamento de um lote colado
# --------------------------------------------------------------------------- #
def _find_cliente(session: Session, order: ParsedOrder) -> Optional[Cliente]:
    if not order.cliente_nome:
        return None
    from .parser import norm
    alvo = norm(order.cliente_nome)
    for c in session.exec(select(Cliente)).all():
        if norm(c.nome) == alvo:
            return c
    return None


def _normalizar_telefone(v: Optional[str]) -> str:
    return re.sub(r"\D", "", v or "")


def _telefones_batem(a: Optional[str], b: Optional[str]) -> bool:
    """Compara só os últimos 8 dígitos: tolera DDI (55) e formatação diferente
    entre o que a Cloud API manda e o que foi digitado/importado no cadastro."""
    da, db = _normalizar_telefone(a), _normalizar_telefone(b)
    return len(da) >= 8 and len(db) >= 8 and da[-8:] == db[-8:]


def encontrar_cliente_por_telefone(session: Session, telefone: str) -> Optional[Cliente]:
    for c in session.exec(select(Cliente)).all():
        if c.telefone and _telefones_batem(c.telefone, telefone):
            return c
    return None


def _upsert_pedido(session: Session, ciclo: Ciclo, *, cliente_id: Optional[int],
                   cliente_texto: str, cliente_nome: Optional[str], localidade: Optional[str],
                   origem: Optional[str], status: str, pendencias: List[str],
                   existente: Optional[Pedido] = None) -> Pedido:
    if existente is None:
        q = select(Pedido).where(Pedido.ciclo_id == ciclo.id)
        for p in session.exec(q).all():
            if cliente_id is not None and p.cliente_id == cliente_id:
                existente = p
                break
            if cliente_id is None and p.cliente_texto == cliente_texto:
                existente = p
                break

    if existente:
        # re-colagem: limpa itens antigos e versiona (Q11)
        for it in session.exec(select(ItemPedido).where(ItemPedido.pedido_id == existente.id)).all():
            session.delete(it)
        pedido = existente
        pedido.versao += 1
    else:
        pedido = Pedido(ciclo_id=ciclo.id)

    pedido.cliente_id = cliente_id
    pedido.cliente_texto = cliente_texto
    pedido.cliente_nome = cliente_nome
    pedido.localidade = localidade
    pedido.origem = origem
    pedido.status = status
    pedido.pendencias = list(pendencias)
    session.add(pedido)
    session.commit()
    session.refresh(pedido)
    return pedido


def _salvar_itens(session: Session, pedido: Pedido, itens: List[ParsedItem]) -> None:
    for it in itens:
        # item fora do ciclo / não reconhecido não entra na compra nem na conta;
        # vira aviso "avisar o cliente" (Q10).
        entregue = "PRODUTO_FORA_DO_CICLO" not in it.pendencias and it.produto_canonico is not None
        session.add(ItemPedido(
            pedido_id=pedido.id,
            entregue=entregue,
            produto_nome=it.produto_canonico,
            produto_texto=it.produto_texto,
            categoria=it.categoria,
            qtd_bruta=it.qtd_bruta,
            linha_bruta=it.linha_bruta,
            unidade_origem=it.unidade_origem,
            qtd_valor=it.qtd_valor,
            qtd_normalizada=it.qtd_normalizada,
            unidade_venda=it.unidade_venda,
            preco_unit=it.preco_unit,
            subtotal=it.subtotal,
            custo_unit=it.custo_unit,
            custo_subtotal=it.custo_subtotal,
            status=it.status,
            pendencias=list(it.pendencias),
            ambiguidade=list(it.ambiguidade),
        ))
    session.commit()


def processar_lote(session: Session, ciclo: Ciclo, texto: str,
                   origem: Optional[str] = None) -> List[Pedido]:
    batch = parse_batch(texto, catalogo_seed(), clientes_seed())
    pedidos_salvos: List[Pedido] = []

    for order in batch.pedidos:
        cliente = _find_cliente(session, order)
        cliente_id = cliente.id if cliente else None
        localidade = order.localidade or (cliente.localidade if cliente else None)
        pedido = _upsert_pedido(
            session, ciclo, cliente_id=cliente_id, cliente_texto=order.cliente_texto,
            cliente_nome=order.cliente_nome, localidade=localidade, origem=origem,
            status=order.status, pendencias=order.pendencias,
        )
        _salvar_itens(session, pedido, order.itens)
        pedidos_salvos.append(pedido)

    return pedidos_salvos


def processar_mensagem_whatsapp(session: Session, ciclo: Ciclo, telefone: str, texto: str,
                                origem: Optional[str],
                                cliente: Optional[Cliente] = None) -> Pedido:
    """Uma mensagem recebida via WhatsApp Cloud API. Se o telefone já bate com um
    cadastro, o cliente é conhecido de cara — sem depender de nome digitado (Q6/Q7).
    Sem cadastro, ainda vira pedido (Q8: nunca descarta), só que pendente por telefone
    até alguém vincular ao cadastro certo. Cada mensagem nova acumula com as anteriores
    do mesmo ciclo e reprocessa tudo (Q11: acumula, não duplica)."""
    cliente_id = cliente.id if cliente else None
    cliente_texto = cliente.nome if cliente else f"WhatsApp {_normalizar_telefone(telefone)}"

    existente = None
    q = select(Pedido).where(Pedido.ciclo_id == ciclo.id)
    for p in session.exec(q).all():
        if cliente_id is not None and p.cliente_id == cliente_id:
            existente = p
            break
        if cliente_id is None and p.cliente_texto == cliente_texto:
            existente = p
            break

    mensagens = (list(existente.mensagens_whatsapp) if existente else []) + [texto]
    itens = parse_itens("\n".join(mensagens), catalogo_seed())

    pendencias = [] if cliente else ["CLIENTE_NAO_IDENTIFICADO"]
    status = "PENDENTE" if (cliente is None or any(it.status == "PENDENTE" for it in itens)) else "OK"

    pedido = _upsert_pedido(
        session, ciclo, cliente_id=cliente_id, cliente_texto=cliente_texto,
        cliente_nome=(cliente.nome if cliente else None),
        localidade=(cliente.localidade if cliente else None),
        origem=origem, status=status, pendencias=pendencias, existente=existente,
    )
    pedido.mensagens_whatsapp = mensagens
    session.add(pedido)
    session.commit()
    session.refresh(pedido)
    _salvar_itens(session, pedido, itens)
    return pedido


# --------------------------------------------------------------------------- #
# IA de normalização (fase 3b) — sugere e aplica, sempre sobre item PENDENTE
# --------------------------------------------------------------------------- #
def _produto_por_canonico(nome: str) -> Optional[ProdutoDef]:
    from .parser import norm as _n
    alvo = _n(nome)
    for p in catalogo_seed():
        if _n(p.nome_canonico) == alvo:
            return p
    return None


def sugerir_item(session: Session, item_id: int, normalizador=None) -> Optional[dict]:
    """Roda a IA só na linha crua de um item pendente e guarda a sugestão no próprio item.
    Não altera preço/quantidade nem o status — sugestão é proposta, aplicação é outro passo."""
    from .ia import normalizador_padrao
    item = session.get(ItemPedido, item_id)
    if item is None or item.status != "PENDENTE":
        return None
    norm_ = normalizador or normalizador_padrao()
    sug = norm_.sugerir(item.linha_bruta or item.produto_texto, catalogo_seed())
    item.sugestao_ia = sug.as_dict()
    session.add(item)
    session.commit()
    return item.sugestao_ia


def aplicar_sugestao(session: Session, item_id: int, produto_canonico: str) -> Optional[ItemPedido]:
    """Aplica um produto canônico a um item, recalculando quantidade/preço pelo parser
    determinístico (nunca pela IA). Usa a quantidade que o cliente já tinha digitado."""
    item = session.get(ItemPedido, item_id)
    if item is None:
        return None
    prod = _produto_por_canonico(produto_canonico)
    if prod is None:
        return None  # produto inexistente: recusa (mesmo guarda-corpo da IA)

    item.produto_nome = prod.nome_canonico
    item.categoria = prod.categoria
    item.unidade_venda = prod.unidade_venda
    item.preco_unit = prod.preco_venda
    item.custo_unit = prod.custo
    item.ambiguidade = []

    valor = item.qtd_valor if item.qtd_valor is not None else settings.QTD_PADRAO_AUSENTE
    qn, pend = normalize_unit(prod, valor, item.unidade_origem)
    item.qtd_normalizada = qn
    if qn is not None:
        item.subtotal = (qn * prod.preco_venda).quantize(_CENTAVOS, rounding=ROUND_HALF_UP)
        item.custo_subtotal = ((qn * prod.custo).quantize(_CENTAVOS, rounding=ROUND_HALF_UP)
                               if prod.custo is not None else None)
    # limpa as pendências de reconhecimento; mantém pendências brandas novas do cálculo
    duras = {"PRODUTO_NAO_RECONHECIDO", "PRODUTO_AMBIGUO", "UNIDADE_INCOMPATIVEL"}
    novas = [p for p in item.pendencias if p not in duras] + list(pend)
    if not prod.disponivel and "PRODUTO_FORA_DO_CICLO" not in novas:
        novas.append("PRODUTO_FORA_DO_CICLO")  # produto reconhecido, mas indisponível na estação
    item.pendencias = novas
    disponivel = prod.disponivel and "PRODUTO_FORA_DO_CICLO" not in pend
    item.entregue = disponivel
    item.status = "OK" if disponivel and qn is not None else "PENDENTE"
    item.sugestao_ia = None
    session.add(item)
    session.commit()
    session.refresh(item)

    # reavalia o status do pedido a partir dos itens
    ped = session.get(Pedido, item.pedido_id)
    if ped:
        itens = session.exec(select(ItemPedido).where(ItemPedido.pedido_id == ped.id)).all()
        item_pend = any(i.status == "PENDENTE" for i in itens)
        cliente_pend = "CLIENTE_NAO_IDENTIFICADO" in (ped.pendencias or [])
        ped.status = "PENDENTE" if (item_pend or cliente_pend) else "OK"
        session.add(ped)
        session.commit()
    return item


# --------------------------------------------------------------------------- #
# Visões
# --------------------------------------------------------------------------- #
def itens_do_ciclo(session: Session, ciclo_id: int):
    pedidos = session.exec(select(Pedido).where(Pedido.ciclo_id == ciclo_id)).all()
    by_pedido = {}
    for p in pedidos:
        by_pedido[p.id] = session.exec(
            select(ItemPedido).where(ItemPedido.pedido_id == p.id)
        ).all()
    return pedidos, by_pedido


def totais_por_produto(session: Session, ciclo_id: int):
    pedidos, by_pedido = itens_do_ciclo(session, ciclo_id)
    agg = {}
    for itens in by_pedido.values():
        for it in itens:
            if not it.entregue or not it.produto_nome or it.qtd_normalizada is None:
                continue
            a = agg.setdefault(it.produto_nome, {
                "qtd": Decimal("0"), "unidade": it.unidade_venda, "valor": Decimal("0"),
                "categoria": it.categoria, "custo_total": Decimal("0"),
            })
            a["qtd"] += it.qtd_normalizada
            a["valor"] += it.subtotal or Decimal("0")
            a["custo_total"] += it.custo_subtotal or Decimal("0")
    return dict(sorted(agg.items()))


def separacao_por_localidade(session: Session, ciclo_id: int):
    pedidos, by_pedido = itens_do_ciclo(session, ciclo_id)
    grupos = defaultdict(list)
    for p in pedidos:
        loc = p.localidade or "SEM LOCALIDADE"
        grupos[loc].append((p, by_pedido[p.id]))
    return dict(sorted(grupos.items()))


def pendencias_do_ciclo(session: Session, ciclo_id: int):
    """Q14 — lista tudo que precisa de decisão, sem travar o cálculo do resto."""
    pedidos, by_pedido = itens_do_ciclo(session, ciclo_id)
    out = []
    for p in pedidos:
        itens_pend = [it for it in by_pedido[p.id] if it.pendencias]
        if itens_pend or p.pendencias:
            out.append({"pedido": p, "itens": itens_pend})
    return out


def rota_de_entrega(session: Session, ciclo_id: int):
    """Q18/Q21-3 — entrega organizada por referência (não por rua):
    localidade -> rota (na ordem) -> cliente (com complemento, pin e itens)."""
    pedidos, by_pedido = itens_do_ciclo(session, ciclo_id)
    clientes = {c.id: c for c in session.exec(select(Cliente)).all()}
    rotas = {r.id: r for r in session.exec(select(PontoReferencia)).all()}

    # agrupa: localidade -> rota_key -> lista de pedidos
    out = defaultdict(lambda: defaultdict(list))
    rota_meta = {}
    for p in pedidos:
        cli = clientes.get(p.cliente_id) if p.cliente_id else None
        loc = p.localidade or (cli.localidade if cli else None) or "SEM LOCALIDADE"
        rota = rotas.get(cli.ponto_referencia_id) if (cli and cli.ponto_referencia_id) else None
        rkey = rota.nome if rota else "Sem rota definida"
        rota_meta[rkey] = rota.ordem if rota else 999
        itens = [it for it in by_pedido[p.id] if it.entregue]
        out[loc][rkey].append({
            "pedido": p, "cliente": cli, "itens": itens,
            "complemento": cli.complemento if cli else None,
            "tipo": cli.tipo_entrega if cli else "ENTREGA",
            "pin": cli.localizacao_pin if cli else None,
            "maps": maps_link(cli.localizacao_pin if cli else None),
            "prioridade": cli.prioridade if cli else False,
        })
    # ordena localidades e rotas (rota pela ordem cadastrada)
    resultado = {}
    for loc in sorted(out.keys()):
        rotas_ordenadas = sorted(out[loc].items(), key=lambda kv: (rota_meta.get(kv[0], 999), kv[0]))
        resultado[loc] = rotas_ordenadas
    return resultado


def contas(session: Session, ciclo_id: int):
    pedidos, by_pedido = itens_do_ciclo(session, ciclo_id)
    resultado = []
    for p in pedidos:
        itens = [it for it in by_pedido[p.id] if it.entregue and it.subtotal is not None]
        total = sum((it.subtotal for it in itens), Decimal("0"))
        avisos = [it for it in by_pedido[p.id] if not it.entregue or it.status == "PENDENTE"]
        resultado.append({"pedido": p, "itens": itens, "total": total, "avisos": avisos})
    return resultado


def resumo(session: Session, ciclo_id: int):
    cont = contas(session, ciclo_id)
    total_geral = sum((c["total"] for c in cont), Decimal("0"))
    recebido = sum((c["total"] for c in cont if c["pedido"].pago), Decimal("0"))
    pendentes_pgto = [c for c in cont if not c["pedido"].pago]
    com_pendencia = sum(1 for c in cont if c["pedido"].status == "PENDENTE")

    # margem prevista (Q8): markup (venda-custo) nos produtos próprios;
    # comissão (~15%) nos itens de parceiro local, que vêm por consignação (Q4).
    _, by_pedido = itens_do_ciclo(session, ciclo_id)
    total_custo = Decimal("0")
    margem = Decimal("0")
    for itens in by_pedido.values():
        for it in itens:
            if not it.entregue or it.subtotal is None:
                continue
            if it.categoria == "PARCEIRO_LOCAL":
                margem += it.subtotal * settings.COMISSAO_PCT
            elif it.custo_subtotal is not None:
                total_custo += it.custo_subtotal
                margem += it.subtotal - it.custo_subtotal
    return {
        "n_pedidos": len(cont),
        "total_geral": total_geral,
        "recebido": recebido,
        "a_receber": total_geral - recebido,
        "n_devendo": len(pendentes_pgto),
        "n_com_pendencia": com_pendencia,
        "total_custo": total_custo,
        "margem": margem,
    }


def lista_de_compra(session: Session, ciclo_id: int):
    """Total pedido por produto + folga (Q17: ~10% kg, ~5% maço/un/bandeja)."""
    totais = totais_por_produto(session, ciclo_id)
    linhas = []
    for prod, a in totais.items():
        un = (a["unidade"] or "").upper()
        folga = settings.FOLGA_KG_PCT if un == "KG" else settings.FOLGA_OUTROS_PCT
        com_folga = (a["qtd"] * (Decimal("1") + folga))
        linhas.append({
            "produto": prod, "unidade": a["unidade"], "qtd": a["qtd"],
            "folga_pct": folga, "com_folga": com_folga, "custo": a.get("custo_total"),
        })
    return linhas


def separacao_por_produto(session: Session, ciclo_id: int):
    """Q18 — para cada produto, quanto vai para cada cliente."""
    _, by_pedido = itens_do_ciclo(session, ciclo_id)
    pedidos = session.exec(select(Pedido).where(Pedido.ciclo_id == ciclo_id)).all()
    ped_by_id = {p.id: p for p in pedidos}
    agg = defaultdict(list)
    for pid, itens in by_pedido.items():
        for it in itens:
            if not it.entregue or not it.produto_nome or it.qtd_normalizada is None:
                continue
            p = ped_by_id[pid]
            agg[it.produto_nome].append({
                "cliente": p.cliente_nome or p.cliente_texto,
                "localidade": p.localidade,
                "qtd": it.qtd_normalizada, "unidade": it.unidade_venda,
            })
    return dict(sorted(agg.items()))


def _brl(v: Decimal) -> str:
    return f"R$ {v:.2f}".replace(".", ",")


_UNID_LABEL = {"FRACAO": ("porção", "porções"), "MACO": ("maço", "maços"),
               "UNIDADE": ("un", "un"), "KG": ("kg", "kg"), "BANDEJA": ("bandeja", "bandejas")}


def _unid_label(unidade, qtd) -> str:
    sing, plur = _UNID_LABEL.get((unidade or "").upper(), (str(unidade or "").lower(),) * 2)
    return sing if qtd == 1 else plur


def texto_conta_whatsapp(conta: dict, ciclo) -> str:
    """Q21 — texto pronto para colar no WhatsApp do cliente (formato brasileiro)."""
    p = conta["pedido"]
    linhas = [f"*Coletivo OM* — conta ({ciclo.rotulo})",
              f"{p.cliente_nome or p.cliente_texto}" + (f" · {p.localidade}" if p.localidade else "")]
    for it in conta["itens"]:
        # pedido por unidade num produto de peso (kg/fração): mostra em unidades, com
        # preço por unidade = subtotal / nº de unidades (kg estimado via peso médio).
        if (it.unidade_origem == "UNIDADE" and (it.unidade_venda or "").upper() in ("KG", "FRACAO")
                and it.qtd_valor and it.subtotal is not None):
            n = it.qtd_valor
            n_str = f"{n:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            preco_un = (it.subtotal / n).quantize(Decimal("0.01"))
            un = "un" if n == 1 else "un"
            linhas.append(f"• {it.produto_nome}: {n_str} {un} × {_brl(preco_un)} = {_brl(it.subtotal)}")
            continue
        q = it.qtd_normalizada
        q_str = f"{q:.2f}".rstrip("0").rstrip(".").replace(".", ",")
        un = _unid_label(it.unidade_venda, q)
        linhas.append(f"• {it.produto_nome}: {q_str} {un} × {_brl(it.preco_unit)} = {_brl(it.subtotal)}")
    if conta["avisos"]:
        nomes = ", ".join((a.produto_nome or a.produto_texto) for a in conta["avisos"])
        linhas.append(f"⚠️ Não incluído(s) neste ciclo: {nomes}")
    linhas.append(f"*Total: {_brl(conta['total'])}*")
    linhas.append("Pagamento via Pix. Obrigado! 🌱")
    return "\n".join(linhas)


# --------------------------------------------------------------------------- #
# Importação de clientes por planilha (CSV / Excel)
# --------------------------------------------------------------------------- #
import csv as _csv
import io as _io
from .parser import norm as _norm, strip_accents as _sa

_COLS = {
    "nome": ["nome", "cliente", "nome completo", "nome do cliente"],
    "localidade": ["localidade", "local", "cidade", "bairro"],
    "rota": ["rota", "ponto de referencia", "referencia", "ponto", "ponto de referência"],
    "complemento": ["complemento", "referencia livre", "obs", "observacao", "observação"],
    "pin": ["pin", "localizacao", "localização", "link", "plus code", "pluscode", "maps"],
    "tipo": ["tipo", "tipo de entrega", "entrega", "entrega/retirada"],
    "prioridade": ["prioridade", "gestante", "filhos"],
    "telefone": ["telefone", "celular", "whatsapp", "numero", "número", "fone"],
}


def _ler_planilha(filename: str, content: bytes):
    fn = (filename or "").lower()
    if fn.endswith(".xlsx") or fn.endswith(".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(_io.BytesIO(content), data_only=True)
        ws = wb.worksheets[0]
        return [list(row) for row in ws.iter_rows(values_only=True)]
    text = None
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = content.decode("utf-8", "ignore")
    linhas = text.splitlines()
    first = linhas[0] if linhas else ""
    delim = ";" if first.count(";") >= first.count(",") else ","
    return [row for row in _csv.reader(_io.StringIO(text), delimiter=delim)]


def _map_columns(headers):
    idx = {}
    norm_headers = [_sa(str(h or "").strip().lower()) for h in headers]
    for key, syns in _COLS.items():
        syns_n = [_sa(s) for s in syns]
        for i, h in enumerate(norm_headers):
            if h in syns_n:
                idx[key] = i
                break
    return idx


def _norm_loc(v):
    if not v:
        return None
    u = _sa(str(v).strip().lower()).upper()
    return u if u in settings.LOCALIDADES else (str(v).strip().upper() or None)


def _norm_tipo(v):
    s = _sa(str(v or "").strip().lower())
    if s.startswith("retir") or "retirada" in s or s == "ponto":
        return "RETIRADA"
    return "ENTREGA"


def _truthy(v):
    return _sa(str(v or "").strip().lower()) in ("sim", "s", "true", "1", "x", "verdadeiro")


def _get_or_create_rota(session: Session, localidade, nome):
    nome = (nome or "").strip()
    if not nome:
        return None
    for r in session.exec(select(PontoReferencia)).all():
        if _norm(r.nome) == _norm(nome) and (r.localidade == localidade or localidade is None):
            return r.id
    maxord = 0
    for r in session.exec(select(PontoReferencia).where(
            PontoReferencia.localidade == localidade)).all():
        maxord = max(maxord, r.ordem)
    nova = PontoReferencia(localidade=localidade or "SEM LOCALIDADE", nome=nome,
                           aliases=[], ordem=maxord + 1)
    session.add(nova)
    session.commit()
    session.refresh(nova)
    return nova.id


def importar_clientes(session: Session, filename: str, content: bytes):
    rows = _ler_planilha(filename, content)
    if not rows:
        return {"criados": 0, "atualizados": 0, "erros": ["Arquivo vazio."]}
    idx = _map_columns(rows[0])
    if "nome" not in idx:
        return {"criados": 0, "atualizados": 0,
                "erros": ["Não encontrei a coluna 'nome'. Confira o cabeçalho."]}

    existentes = session.exec(select(Cliente)).all()
    criados = atualizados = 0
    for r in rows[1:]:
        def cell(key):
            i = idx.get(key)
            return r[i] if (i is not None and i < len(r)) else None

        nome = str(cell("nome") or "").strip()
        if not nome:
            continue
        loc = _norm_loc(cell("localidade"))
        rota_id = _get_or_create_rota(session, loc, str(cell("rota") or "").strip())
        compl = str(cell("complemento") or "").strip() or None
        pin = str(cell("pin") or "").strip() or None
        tipo = _norm_tipo(cell("tipo"))
        prio = _truthy(cell("prioridade"))
        tel = str(cell("telefone") or "").strip() or None

        alvo = None
        for c in existentes:
            if _norm(c.nome) == _norm(nome) and (loc is None or c.localidade == loc):
                alvo = c
                break
        if alvo is None:
            alvo = Cliente(nome=nome)
            existentes.append(alvo)
            criados += 1
        else:
            atualizados += 1
        alvo.localidade = loc or alvo.localidade
        alvo.ponto_referencia_id = rota_id or alvo.ponto_referencia_id
        alvo.complemento = compl if compl is not None else alvo.complemento
        alvo.localizacao_pin = pin if pin is not None else alvo.localizacao_pin
        alvo.tipo_entrega = tipo
        alvo.prioridade = prio
        alvo.telefone = tel if tel is not None else alvo.telefone
        session.add(alvo)
    session.commit()
    return {"criados": criados, "atualizados": atualizados, "erros": []}


def modelo_csv() -> str:
    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow(["nome", "localidade", "rota", "complemento", "pin", "tipo", "prioridade", "telefone"])
    w.writerow(["Christina", "JIJOCA", "Condomínio Conduru 1", "Casa 12, portão verde",
                "https://maps.google.com/?q=-2.7965,-40.5095", "entrega", "nao", "88999990001"])
    w.writerow(["Adriano", "JERI", "Rota Praia", "Quiosque azul na beira",
                "8F2X+9X Jijoca", "entrega", "nao", "88999990002"])
    w.writerow(["Elaine", "BARRINHA", "Rota Barrinha", "Ao lado da padaria do João",
                "", "retirada", "sim", "88999990003"])
    return buf.getvalue()


def listar_clientes(session: Session):
    clientes = session.exec(select(Cliente).order_by(Cliente.localidade, Cliente.nome)).all()
    rotas = {r.id: r for r in session.exec(select(PontoReferencia)).all()}
    out = []
    for c in clientes:
        rota = rotas.get(c.ponto_referencia_id) if c.ponto_referencia_id else None
        out.append({"cliente": c, "rota_nome": rota.nome if rota else None,
                    "maps": maps_link(c.localizacao_pin)})
    return out


def listar_rotas(session: Session):
    rotas = session.exec(select(PontoReferencia).order_by(
        PontoReferencia.localidade, PontoReferencia.ordem)).all()
    return rotas


def atualizar_cadastro(session: Session, cliente_id: int, ponto_referencia_id, complemento,
                       localizacao_pin, tipo_entrega, prioridade, telefone=None):
    c = session.get(Cliente, cliente_id)
    if not c:
        return None
    c.ponto_referencia_id = ponto_referencia_id or None
    c.complemento = complemento or None
    c.localizacao_pin = localizacao_pin or None
    c.tipo_entrega = tipo_entrega or "ENTREGA"
    c.prioridade = bool(prioridade)
    c.telefone = (telefone or "").strip() or None
    session.add(c)
    session.commit()
    return c


def marcar_pago(session: Session, pedido_id: int, pago: bool, comprovante: Optional[str] = None):
    p = session.get(Pedido, pedido_id)
    if not p:
        return None
    p.pago = pago
    p.pago_em = datetime.utcnow() if pago else None
    if comprovante is not None:
        p.comprovante_ref = comprovante or None
    session.add(p)
    session.commit()
    return p
