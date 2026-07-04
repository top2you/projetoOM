"""Motor de parsing de pedidos colados — determinístico, sem LLM.

Cada etapa é uma função pura, testável isoladamente. O parser NÃO toca no banco:
recebe um catálogo + lista de clientes conhecidos e devolve estruturas Pydantic.

Regra de ouro: na dúvida, GERA PENDÊNCIA, não palpite.
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING, ROUND_FLOOR
from typing import List, Optional

from pydantic import BaseModel, Field

from .config import settings, Arredondamento

_CENTAVOS = Decimal("0.01")


# --------------------------------------------------------------------------- #
# Estruturas de entrada (catálogo / clientes) e saída (pedidos parseados)
# --------------------------------------------------------------------------- #
class ProdutoDef(BaseModel):
    nome_canonico: str
    aliases: List[str] = []
    categoria: str = "PERECIVEL"
    unidade_venda: str = "UNIDADE"          # KG | MACO | UNIDADE | FRACAO | BANDEJA
    peso_fracao_g: Optional[int] = None     # obrigatório p/ FRACAO
    peso_medio_g: Optional[int] = None      # peso médio de 1 unidade (p/ pedido por unidade em produto de peso)
    preco_venda: Decimal = Decimal("0")
    custo: Optional[Decimal] = None         # Preço Entrada — usado p/ margem prevista (Q8)
    tipo_precificacao: str = "MARKUP"       # MARKUP | COMISSAO
    disponivel: bool = True
    # extras com variações por tamanho/tipo (lista de produtos extras):
    base_nome: Optional[str] = None         # nome sem o tamanho ("Óleo de coco extra virgem")
    especificacao: Optional[str] = None     # tamanho/embalagem ("500ml", "200g", "20 unidades")
    origem: Optional[str] = None            # fornecedor/produtor (aba da planilha)


class ClienteDef(BaseModel):
    nome: str
    localidade: Optional[str] = None
    prioridade: bool = False


class ParsedItem(BaseModel):
    produto_texto: str
    produto_canonico: Optional[str] = None
    categoria: Optional[str] = None
    qtd_bruta: str
    linha_bruta: str
    qtd_valor: Optional[Decimal] = None
    unidade_origem: Optional[str] = None     # G | KG | MACO | UNIDADE | FRACAO | DUZIA
    qtd_normalizada: Optional[Decimal] = None
    unidade_venda: Optional[str] = None
    preco_unit: Optional[Decimal] = None
    subtotal: Optional[Decimal] = None
    custo_unit: Optional[Decimal] = None     # p/ margem prevista (Q8)
    custo_subtotal: Optional[Decimal] = None
    ambiguidade: List[str] = Field(default_factory=list)  # opções quando PRODUTO_AMBIGUO
    status: str = "OK"                       # OK | PENDENTE
    pendencias: List[str] = Field(default_factory=list)


class ParsedOrder(BaseModel):
    cliente_texto: str
    cliente_nome: Optional[str] = None
    localidade: Optional[str] = None
    cliente_conhecido: bool = False
    prioridade: bool = False
    itens: List[ParsedItem] = Field(default_factory=list)
    status: str = "OK"
    pendencias: List[str] = Field(default_factory=list)


class ParsedBatch(BaseModel):
    pedidos: List[ParsedOrder] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Normalização
# --------------------------------------------------------------------------- #
def strip_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )


def norm(s: str) -> str:
    """minúsculas, sem acento, pontuação virando espaço, espaços colapsados."""
    s = strip_accents(s.lower())
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _singularizar(n: str) -> str:
    """Plural -> singular simples: tira o 's' final de palavras (>3 letras).
    Cobre os regulares ('pepinos'->'pepino', 'tomates'->'tomate'); usado só como
    fallback quando o texto original não casa, então não atrapalha casamentos exatos."""
    return " ".join(t[:-1] if len(t) > 3 and t.endswith("s") else t for t in n.split())


# números por extenso
_EXTENSO = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5,
    "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "meia": Decimal("0.5"),
    "meio": Decimal("0.5"),
}

# unidades reconhecidas no texto -> unidade de origem canônica
_UNIDADES = [
    (r"kg|quilos?|kilos?", "KG"),
    (r"g|gramas?", "G"),
    (r"macos?|maco|mac", "MACO"),
    (r"bandejas?|band|bdj", "BANDEJA"),
    (r"unidades?|unid|un|und", "UNIDADE"),
    (r"pacotes?|pct|pcte|fracoes?|fracao|fracos?|porcoes?|porcao", "FRACAO"),
]


_SIZE_RE = re.compile(r"\b(\d+[.,]?\d*)\s*(kg|g|ml|l|un|unidades?|bolinhas?)\b")


def _extrair_spec(n: str):
    """Separa um tamanho do texto: 'oleo de coco 500ml' -> ('500ml', 'oleo de coco')."""
    m = _SIZE_RE.search(n)
    if not m:
        return None, n
    spec = (m.group(1) + m.group(2)).replace(" ", "").replace(",", ".")
    name = (n[:m.start()] + " " + n[m.end():]).strip()
    return spec, re.sub(r"\s+", " ", name).strip()


class _Catalogo:
    """Índice de produtos. Resolução em camadas:
    1) apelido/nome exato (apelidos curados do Eduardo têm prioridade);
    2) casamento por substantivo-cabeça (1ª palavra) + subconjunto de tokens;
    3) desambiguação por tamanho; senão, marca ambiguidade.
    """

    def __init__(self, produtos: List[ProdutoDef], clientes: Optional[List[ClienteDef]] = None):
        self.produtos = produtos
        self.clientes = clientes or []
        self._idx = {}  # exato: norm(nome/alias) -> produto
        for p in produtos:
            for token in [p.nome_canonico] + list(p.aliases):
                self._idx[norm(token)] = p
        self._cli = {norm(c.nome): c for c in self.clientes}

    def _base_tokens(self, p: ProdutoDef):
        return norm(p.base_nome or p.nome_canonico).split()

    def resolve(self, texto: str):
        """Devolve (produto | None, candidatos_ambiguos: List[str]).
        Se não casar no texto original, tenta a forma singular ("pepinos" -> "pepino")."""
        n = norm(texto)
        if not n:
            return None, []
        prod, amb = self._resolve_n(n)
        if prod is None and not amb:
            ns = _singularizar(n)
            if ns != n:
                return self._resolve_n(ns)
        return prod, amb

    def _resolve_n(self, n: str):
        # 1) exato (apelidos curados, nomes completos)
        if n in self._idx:
            return self._idx[n], []
        toks = n.split()
        for size in (4, 3, 2, 1):
            for i in range(len(toks) - size + 1):
                sub = " ".join(toks[i:i + size])
                if sub in self._idx:
                    return self._idx[sub], []
        # 2) casamento por cabeça + subconjunto
        spec, nome_part = _extrair_spec(n)
        name_tokens = set(nome_part.split())
        if not name_tokens:
            return None, []
        head = nome_part.split()[0]
        scored = []
        for p in self.produtos:
            bt = self._base_tokens(p)
            if not bt or bt[0] != head:           # exige mesmo substantivo-cabeça
                continue
            bset = set(bt)
            if bset <= name_tokens or name_tokens <= bset:
                scored.append((len(bset & name_tokens), p))
        if not scored:
            return None, []
        maxs = max(s for s, _ in scored)
        melhores = [p for s, p in scored if s == maxs]
        if len(melhores) == 1:
            return melhores[0], []
        # 3) empate -> tenta pelo tamanho informado
        if spec:
            porspec = [p for p in melhores
                       if p.especificacao and norm(p.especificacao).replace(" ", "") == spec]
            if len(porspec) == 1:
                return porspec[0], []
        return None, [p.nome_canonico for p in melhores]

    # compatibilidade
    def resolve_produto(self, texto: str) -> Optional[ProdutoDef]:
        return self.resolve(texto)[0]

    def tem_produto_token(self, n: str) -> bool:
        toks = n.split()
        return any(t in self._idx for t in toks) or n in self._idx

    def resolve_cliente(self, nome: str) -> Optional[ClienteDef]:
        return self._cli.get(norm(nome))


_LOC_NORM = set(settings.LOCALIDADES)


# --------------------------------------------------------------------------- #
# Detecção de cabeçalho de cliente
# --------------------------------------------------------------------------- #
def is_header(line: str, cat: _Catalogo) -> bool:
    n = norm(line)
    if not n:
        return False
    toks = n.split()
    # termina com localidade conhecida -> é cabeçalho ("Christina Jijoca")
    if toks[-1].upper() in _LOC_NORM:
        return True
    # nome completo bate com cliente conhecido
    if n in cat._cli:
        return True
    # nome (sem sufixo de localidade) bate com cliente conhecido
    if len(toks) > 1 and toks[-1].upper() in _LOC_NORM and " ".join(toks[:-1]) in cat._cli:
        return True
    # fallback: sem dígito, sem extenso, sem produto reconhecido e curto
    has_digit = any(c.isdigit() for c in n)
    has_extenso = any(t in _EXTENSO for t in toks)
    has_product = cat.tem_produto_token(n)
    if not has_digit and not has_extenso and not has_product and len(toks) <= 4:
        return True
    return False


def parse_client(line: str, cat: _Catalogo) -> ParsedOrder:
    raw = line.strip().rstrip(":").strip()
    toks = raw.split()
    localidade = None
    nome_tokens = toks
    if toks and strip_accents(toks[-1].lower()).upper() in _LOC_NORM:
        localidade = strip_accents(toks[-1].lower()).upper()
        nome_tokens = toks[:-1]
    nome = " ".join(nome_tokens).strip(" -()")
    cli = cat.resolve_cliente(nome)
    order = ParsedOrder(cliente_texto=raw, cliente_nome=nome or None, localidade=localidade)
    if cli:
        order.cliente_conhecido = True
        order.prioridade = cli.prioridade
        if not order.localidade:
            order.localidade = cli.localidade
    else:
        order.status = "PENDENTE"
        order.pendencias.append("CLIENTE_NAO_IDENTIFICADO")
    return order


# --------------------------------------------------------------------------- #
# Extração de quantidade
# --------------------------------------------------------------------------- #
def _to_decimal(num: str) -> Decimal:
    return Decimal(num.replace(".", "").replace(",", ".")) if "," in num else Decimal(num)


_UNIT_ALT = "|".join(pat for pat, _ in _UNIDADES)


def _match_unit(token: str) -> Optional[str]:
    t = strip_accents(token.lower())
    for pat, canon in _UNIDADES:
        if re.fullmatch(pat, t):
            return canon
    return None


def _unidade_por_grandeza(val: Decimal) -> Optional[str]:
    """Número SOLTO (sem kg/g/un escrito): infere a unidade pela grandeza.
      inteiro >= LIMITE_GRAMAS_G -> "G"        ("100 de pepino" = 100 g)
      inteiro  <  LIMITE_GRAMAS_G -> "UNIDADE"  ("2 pepinos"     = 2 unidades)
      com vírgula (1,5 etc.)      -> None       (assume a unidade de venda do produto)
    Aplica-se só a número digitado pelo cliente, NUNCA ao padrão de quantidade ausente."""
    if val != val.to_integral_value():
        return None
    return "G" if val >= settings.LIMITE_GRAMAS_G else "UNIDADE"


def extract_qty(line: str):
    """Devolve (qtd_valor: Decimal|None, unidade_origem, qtd_bruta, resto_texto, pendencias)."""
    pend: List[str] = []
    n_line = strip_accents(line.lower())

    # 1) dúzia: "meia dúzia", "uma dúzia", "2 dúzias", "dúzia"
    m = re.search(r"(meia|meio|uma?|dois|duas|\d+[.,]?\d*)?\s*d[uú]zias?", n_line)
    if m:
        mult_raw = (m.group(1) or "uma").strip()
        if mult_raw in _EXTENSO:
            mult = Decimal(str(_EXTENSO[mult_raw]))
        elif re.match(r"\d", mult_raw):
            mult = _to_decimal(mult_raw)
        else:
            mult = Decimal("1")
        val = mult * settings.DUZIA
        bruta = line[m.start():m.end()].strip()
        resto = (line[:m.start()] + " " + line[m.end():]).strip()
        return val, "UNIDADE", bruta, resto, pend

    # 2) número + unidade colada/espacada: "800g", "1,5 kg", "2 maços", "3 un"
    m = re.search(r"(\d+[.,]?\d*)\s*([a-zçãáéíóúâêô]+)", n_line)
    if m and _match_unit(m.group(2)):
        val = _to_decimal(m.group(1))
        unidade = _match_unit(m.group(2))
        bruta = line[m.start():m.end()].strip()
        resto = (line[:m.start()] + " " + line[m.end():]).strip()
        return val, unidade, bruta, resto, pend

    # 3) extenso + unidade: "dois maços", "uma unidade"
    m = re.search(r"\b(um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez)\s+([a-zçãáéíóúâêô]+)", n_line)
    if m and _match_unit(m.group(2)):
        val = Decimal(str(_EXTENSO[m.group(1)]))
        unidade = _match_unit(m.group(2))
        bruta = line[m.start():m.end()].strip()
        resto = (line[:m.start()] + " " + line[m.end():]).strip()
        return val, unidade, bruta, resto, pend

    # 4) número solto (no início ou trailing): "2 alface", "brocoli 400g" já cai no (2)
    m = re.search(r"(\d+[.,]?\d*)", n_line)
    if m:
        val = _to_decimal(m.group(1))
        bruta = line[m.start():m.end()].strip()
        resto = (line[:m.start()] + " " + line[m.end():]).strip()
        return val, _unidade_por_grandeza(val), bruta, resto, pend

    # 5) extenso solto no início: "dois tomates"
    m = re.match(r"\s*(um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|meia|meio)\b", n_line)
    if m:
        val = Decimal(str(_EXTENSO[m.group(1)]))
        bruta = line[m.start(1):m.end(1)].strip()
        resto = (line[:m.start(1)] + " " + line[m.end(1):]).strip()
        return val, _unidade_por_grandeza(val), bruta, resto, pend

    # sem quantidade -> assume padrão
    pend.append("QTD_ASSUMIDA")
    return settings.QTD_PADRAO_AUSENTE, None, "", line.strip(), pend


def _limpar_produto(texto: str) -> str:
    t = texto.strip()
    t = re.sub(r"^\s*[-•*]+\s*", "", t)
    t = re.sub(r"^\s*(de|da|do|x)\s+", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+(de|da|do)\s*$", "", t, flags=re.IGNORECASE)
    return t.strip(" -:•*")


# --------------------------------------------------------------------------- #
# Normalização de unidade -> unidade de venda do produto
# --------------------------------------------------------------------------- #
def _arredonda_fracao(valor: Decimal):
    """Devolve (valor_arredondado, parcial?)."""
    if valor == valor.to_integral_value():
        return valor.to_integral_value(), False
    modo = settings.ARREDONDAMENTO_FRACAO
    if modo == Arredondamento.CEIL:
        return valor.to_integral_value(rounding=ROUND_CEILING), True
    if modo == Arredondamento.FLOOR:
        return valor.to_integral_value(rounding=ROUND_FLOOR), True
    return valor.to_integral_value(rounding=ROUND_HALF_UP), True


def normalize_unit(prod: ProdutoDef, valor: Decimal, unidade_origem: Optional[str]):
    """Devolve (qtd_normalizada: Decimal|None, pendencias)."""
    pend: List[str] = []
    uv = prod.unidade_venda

    if uv == "KG":
        if unidade_origem == "G":
            return valor / Decimal("1000"), pend
        if unidade_origem == "KG":
            return valor, pend
        if unidade_origem == "UNIDADE":
            # pedido por unidade num produto vendido por peso: estima kg pelo peso médio.
            peso = prod.peso_medio_g or settings.PESO_MEDIO_UNIDADE_G
            pend.append("PESO_MEDIO")
            return (valor * Decimal(peso)) / Decimal("1000"), pend
        if unidade_origem is None:
            pend.append("UNIDADE_ASSUMIDA")  # assume kg
            return valor, pend
        pend.append("UNIDADE_INCOMPATIVEL")
        return None, pend

    if uv == "FRACAO":
        peso = prod.peso_fracao_g
        if unidade_origem == "G" and peso:
            v, parcial = _arredonda_fracao(valor / Decimal(peso))
            if parcial:
                pend.append("FRACAO_PARCIAL")
            return v, pend
        if unidade_origem == "KG" and peso:
            v, parcial = _arredonda_fracao((valor * Decimal("1000")) / Decimal(peso))
            if parcial:
                pend.append("FRACAO_PARCIAL")
            return v, pend
        # número solto pequeno -> contagem de porções ("2 brócolis" = 2 porções)
        if unidade_origem in ("FRACAO", "UNIDADE", None):
            return valor, pend
        pend.append("UNIDADE_INCOMPATIVEL")
        return None, pend

    if uv in ("MACO", "UNIDADE", "BANDEJA"):
        # unidades de contagem: o número solto (G/UNIDADE inferidos ou sem unidade) é a contagem.
        if unidade_origem in (uv, None, "UNIDADE", "G"):
            return valor, pend
        pend.append("UNIDADE_INCOMPATIVEL")
        return None, pend

    pend.append("UNIDADE_INCOMPATIVEL")
    return None, pend


# --------------------------------------------------------------------------- #
# Item e lote
# --------------------------------------------------------------------------- #
def parse_item(line: str, cat: _Catalogo) -> ParsedItem:
    valor, unidade_origem, qtd_bruta, resto, pend = extract_qty(line)
    produto_texto = _limpar_produto(resto)
    item = ParsedItem(
        produto_texto=produto_texto,
        qtd_bruta=qtd_bruta,
        linha_bruta=line.strip(),
        qtd_valor=valor,
        unidade_origem=unidade_origem,
        pendencias=list(pend),
    )

    prod, candidatos = cat.resolve(produto_texto)
    if prod is None:
        item.status = "PENDENTE"
        if candidatos:
            item.ambiguidade = candidatos
            item.pendencias.append("PRODUTO_AMBIGUO")
        else:
            item.pendencias.append("PRODUTO_NAO_RECONHECIDO")
        return item

    item.produto_canonico = prod.nome_canonico
    item.categoria = prod.categoria
    item.unidade_venda = prod.unidade_venda
    item.preco_unit = prod.preco_venda
    item.custo_unit = prod.custo

    if not prod.disponivel:
        item.status = "PENDENTE"
        item.pendencias.append("PRODUTO_FORA_DO_CICLO")

    qn, pend2 = normalize_unit(prod, valor, unidade_origem)
    item.pendencias.extend(pend2)
    item.qtd_normalizada = qn
    if qn is not None:
        item.subtotal = (qn * prod.preco_venda).quantize(_CENTAVOS, rounding=ROUND_HALF_UP)
        if prod.custo is not None:
            item.custo_subtotal = (qn * prod.custo).quantize(_CENTAVOS, rounding=ROUND_HALF_UP)
    if "UNIDADE_INCOMPATIVEL" in item.pendencias or "PRODUTO_NAO_RECONHECIDO" in item.pendencias:
        item.status = "PENDENTE"
    if item.pendencias and item.status == "OK":
        # pendências brandas (QTD_ASSUMIDA, FRACAO_PARCIAL, UNIDADE_ASSUMIDA) sinalizam mas não bloqueiam
        item.status = "OK"
    return item


def parse_itens(texto: str, produtos: List[ProdutoDef],
                clientes: Optional[List[ClienteDef]] = None) -> List[ParsedItem]:
    """Parseia linhas de item com cliente já conhecido por outro meio (ex.: WhatsApp
    identificado pelo telefone) — pula a detecção de cabeçalho, cada linha não vazia é item."""
    cat = _Catalogo(produtos, clientes)
    return [parse_item(line.strip(), cat) for line in texto.splitlines() if line.strip()]


def parse_batch(texto: str, produtos: List[ProdutoDef],
                clientes: Optional[List[ClienteDef]] = None) -> ParsedBatch:
    cat = _Catalogo(produtos, clientes)
    batch = ParsedBatch()
    current: Optional[ParsedOrder] = None

    for raw_line in texto.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if is_header(line, cat):
            current = parse_client(line, cat)
            batch.pedidos.append(current)
            continue
        if current is None:
            # itens antes de qualquer cabeçalho -> cliente desconhecido
            current = ParsedOrder(cliente_texto="(sem identificação)", status="PENDENTE",
                                  pendencias=["CLIENTE_NAO_IDENTIFICADO"])
            batch.pedidos.append(current)
        item = parse_item(line, cat)
        current.itens.append(item)

    # consolida status do pedido a partir dos itens
    for ped in batch.pedidos:
        if any(it.status == "PENDENTE" for it in ped.itens) and "PENDENTE" not in ped.status:
            ped.status = "PENDENTE"
    return batch
