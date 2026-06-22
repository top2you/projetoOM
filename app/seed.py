"""Catálogo real do Coletivo OM (tabela enviada pelo Eduardo, jun/2026) e clientes.

Fonte: "Tabela de produtos e preços.xlsx" — colunas Produto / Un / Preço Entrada (custo) /
Preço Saída (venda). Apelidos vêm da pergunta 3 dos esclarecimentos.
Preços estáveis no ano (definidos em fevereiro — Q5).
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import List, Optional, Tuple

from .parser import ProdutoDef, ClienteDef

# (nome, unidade_col, custo, venda) — exatamente como na planilha.
_TABELA = [
    ("Abóbora Menina", "kg", 4.50, 6.50), ("Abóbora Cabocla", "kg", 4.50, 6.50),
    ("Abóbora Jacaré", "kg", 4.50, 6.50), ("Abobrinha", "kg", 4.70, 5.95),
    ("Abacate", "kg", 5.50, 8.95), ("Agrião", "Maço", 2.50, 3.95),
    ("Almeirão", "Maço", 2.50, 3.95), ("Alho Poró", "Maço", 2.50, 4.50),
    ("Alface Americana", "Un", 2.75, 3.75), ("Alface Crespa", "Un", 2.50, 3.50),
    ("Alface Roxa", "Un", 2.50, 3.50), ("Alface Lisa", "Un", 2.50, 3.50),
    ("Alface Romana", "Un", 2.70, 3.50), ("Alecrim", "Maço", 3.50, 5.50),
    ("Acelga", "kg", 5.00, 7.50), ("Banana", "kg", 3.50, 5.50),
    ("Batata Doce", "kg", 3.50, 4.95), ("Batata Doce Branca", "kg", 4.50, 5.50),
    ("Batata Doce Polpa Roxa", "kg", 5.00, 7.50), ("Batata Jerimum", "kg", 5.00, 7.50),
    ("Batata Yacon", "500g", 5.00, 7.50), ("Berinjela", "kg", 4.50, 5.95),
    ("Beterraba", "kg", 5.00, 7.95), ("Brócolis", "400g", 6.00, 9.50),
    ("Boldo", "Maço", 2.50, 3.50), ("Capim Santo", "Maço", 2.50, 3.50),
    ("Cebola", "Maço", 6.50, 9.95), ("Cebolinha", "Maço", 1.75, 2.50),
    ("Cenoura", "500g", 3.00, 4.50), ("Cenoura C/ Folhas", "Maço", 6.50, 10.00),
    ("Cenouras Mini", "500g", 6.00, 9.50), ("Chuchu", "500g", 2.00, 2.75),
    ("Coco Seco", "Un", 1.75, 3.00), ("Coentro", "Maço", 1.75, 2.50),
    ("Couve Manteiga", "Maço", 2.50, 3.50), ("Couve Flor", "500g", 7.50, 11.50),
    ("Couve Chinesa", "Un", 6.00, 9.00), ("Escarola", "Un", 2.50, 3.95),
    ("Erva Doce / Funcho", "Un", 6.00, 9.50), ("Espinafre", "Maço", 2.50, 3.50),
    ("Frutas Vermelhas", "Bandeja", 12.50, 18.75), ("Hortelã", "Maço", 2.50, 3.50),
    ("Laranja", "kg", 3.80, 5.95), ("Limão", "kg", 3.80, 5.95),
    ("Limão Siciliano", "kg", 10.00, 19.00), ("Macaxeira", "kg", 3.50, 4.50),
    ("Mamão Formosa", "kg", 6.00, 9.00), ("Mamão Havaí Papaya", "kg", 8.00, 12.00),
    ("Manjericão", "Maço", 2.50, 3.50), ("Manjericão Grande", "Maço", 2.50, 3.50),
    ("Maracujá", "kg", 7.50, 9.95), ("Maxixe", "500g", 3.00, 4.50),
    ("Milho Verde", "Bandeja", 4.50, 6.75), ("Morango", "Bandeja", 12.50, 17.50),
    ("Nabo", "500g", 3.00, 6.00), ("Nirá", "Maço", 2.50, 3.95),
    ("Orégano", "Maço", 3.50, 5.95), ("Quiabo", "300g", 2.00, 3.50),
    ("Ora Pro Nobis", "Maço", 3.50, 5.50), ("Pepino", "kg", 4.00, 5.95),
    ("Pepino Japonês", "kg", 6.00, 9.00), ("Pepino Mini", "kg", 9.00, 13.50),
    ("Pimentão Amarelo", "300g", 4.00, 6.00), ("Pimentão Verde", "500g", 3.50, 5.25),
    ("Pimentão Vermelho", "300g", 4.00, 6.00), ("Pimenta De Cheiro", "300g", 1.50, 3.00),
    ("Pimenta Biquinho", "300g", 4.00, 6.00), ("Pimenta Dedo De Moça", "300g", 4.00, 6.00),
    ("Pimenta Malagueta", "300g", 4.00, 6.00), ("Rabanete", "Maço", 2.90, 3.95),
    ("Repolho Verde", "kg", 4.50, 7.50), ("Repolho Roxo", "kg", 6.50, 11.00),
    ("Rúcula", "Maço", 2.50, 3.50), ("Salsão", "Maço", 6.00, 9.00),
    ("Salsinha", "Maço", 2.60, 3.50), ("Tomate Cajá", "kg", 8.00, 9.95),
    ("Tomate Cereja", "Bandeja", 5.50, 8.95), ("Tomate Mesa", "kg", 8.00, 9.95),
    ("Tangerina", "kg", 4.00, 7.50), ("Tomilho", "Maço", 3.50, 5.95),
    ("Vagem", "300g", 2.50, 4.00),
]

# Apelidos/variações (Q3). Acentos e maiúsculas já são tratados pela normalização do parser;
# aqui ficam só os sinônimos semânticos. Chave = nome canônico.
_ALIASES = {
    "Abóbora Menina": ["jerimum", "abobora"],
    "Macaxeira": ["mandioca", "aipim"],
    "Erva Doce / Funcho": ["funcho", "erva doce"],
    "Salsinha": ["salsa"],
    "Couve Manteiga": ["couve"],
    "Ora Pro Nobis": ["orapronobis", "ora-pro-nobis"],
    "Batata Jerimum": ["batata polpa laranja", "batata creme", "batata cenoura"],
    "Batata Doce Polpa Roxa": ["batata roxa", "batata beterraba"],
    "Batata Yacon": ["batata bacon"],
    "Alface Crespa": ["alface"],
    "Alface Lisa": ["alface baby", "alface mimosa"],
    "Tomate Mesa": ["tomate"],
    "Repolho Verde": ["repolho"],
    "Pimentão Verde": ["pimentao"],
}

# Itens fora de estação NESTE ciclo (exemplo — ajustar por ciclo). Exercita PRODUTO_FORA_DO_CICLO.
_INDISPONIVEIS_CICLO = {"Morango", "Frutas Vermelhas"}


# Produtos extras (parceiros locais / outras origens) — "Lista produtos extras.xlsx".
# Cada fornecedor é uma aba. Preço Saída = venda; Entrada = custo (quando informado).
# origem, produto(base), un, especificacao, entrada, saida
_EXTRAS = [
    ("OM", "Ovos caipira", "Bandeja", "20 unidades", 20, 27),
    ("OM", "Shimeji Branco", "Bandeja", "200g", 15, 25),
    ("OM", "Shimeji Salmão", "Bandeja", "200g", 15, 25),
    ("OM", "Shimeji Preto", "Bandeja", "200g", None, 26),
    ("OM", "Cogumelo Paris", "Bandeja", "200g", None, 25.95),
    ("OM", "Cogumelo Portobello", "Bandeja", "200g", None, 25),
    ("OM", "Shitake", "Bandeja", "200g", None, 25),
    ("OM", "Tofu", "Unidade", "500g", None, 27),
    ("OM", "Café Agroecológico em Grãos", "Saco de papel", "200g", None, 26.95),
    ("OM", "Café Agroecológico Moído", "Saco de papel", "200g", None, 25.95),
    ("OM", "Mel de Jandaíra", "Pote de vidro", "100ml", None, 25),
    ("OM", "Mel Florada Silvestre da Caatinga", "Pote de vidro", "800g", None, 39.95),
    ("OM", "Mel de Aroeira dos Inhamuns", "Pote de vidro", "400g", None, 22),
    ("OM", "Mel no Favo", "Pote plástico", "600g", None, 32.95),
    ("OM", "Açaí Especial", "Saco plástico", "500g", None, 19.5),
    ("OM", "Chá Casca de Cacau", "Saco de papel", "100g", None, 7.5),
    ("OM", "Nibs de Cacau", "Saco de papel", "100g", None, 19.5),
    ("OM", "Chocolate 70% Cacau Vegano", "Caixa de papel", "20g", None, 5),
    ("OM", "Chocolate 50% Cacau ao Leite sem Açúcar", "Caixa de papel", "20g", None, 5),
    ("OM", "Mel de Caju", "Pote de vidro", "200ml", None, 18),
    ("OM", "Cajuína", "Pote de vidro", "1000ml", None, 7.5),
    ("OM", "Tahine", "Pote de vidro", "250g", None, 25),
    ("OM", "Açúcar de Coco", "Saco plástico", "250g", None, 12),
    ("OM", "Leite de Coco em Pó", "Saco plástico", "150g", None, 12),
    ("OM", "Óleo de Coco Extra Virgem", "Pote de vidro", "200ml", None, 15.95),
    ("OM", "Óleo de Coco Extra Virgem", "Pote de vidro", "275ml", None, 19.95),
    ("OM", "Óleo de Coco sem Sabor", "Pote de vidro", "500ml", None, 37.5),
    ("OM", "Vinagre de Maçã Orgânico", "Pet", "530ml", None, 35),
    ("OM", "Amêndoas Cruas", "Saco de papel", "200g", None, 25),
    ("OM", "Tâmaras", "Saco de papel", "200g", None, 15),
    ("OM", "Grão de Bico", "Saco de papel", "500g", None, 10),
    ("OM", "Canela em Pó", "Saco de papel", "50g", None, 3),
    ("OM", "Mix de Sementes", "Saco de papel", "100g", None, 7.5),
    ("OM", "Sementes de Girassol sem Casca", "Saco de papel", "100g", None, 4.5),
    ("OM", "Sementes de Chia", "Saco de papel", "200g", None, 8),
    ("OM", "Sementes de Gergelim Branco", "Saco de papel", "200g", None, 7.9),
    ("Impari", "Empanadas Argentinas", "Saco plástico", "1 unidade", None, 13.5),
    ("Impari", "Pão Tortilha Artesanal", "Saco plástico", "5 unidades", None, 10),
    ("Impari", "Pão Tortilha Artesanal", "Saco plástico", "10 unidades", None, 19),
    ("Impari", "Geleia Caseira de Abacaxi", "Pote de vidro", "220ml", None, 25),
    ("Impari", "Geleia Caseira de Goiaba", "Pote de vidro", "220ml", None, 25),
    ("Impari", "Brigadeiro de Colher com Cacau", "Pote de vidro", "1 unidade", None, 9),
    ("Papoula", "Falafel", "Saco plástico", "4 bolinhas", None, 25),
    ("Papoula", "Falafel", "Saco plástico", "8 bolinhas", None, 47),
    ("Papoula", "Burger de Feijão Preto", "Saco plástico", "2 unidades", None, 18),
    ("Papoula", "Burger de Ervilha e Batata Doce", "Saco plástico", "3 unidades", None, 18),
    ("Papoula", "Molho de Manga", "Pote de vidro", "250ml", None, 25),
    ("Wild Flora", "Manteiga Ghee", "Pote de vidro", "240g", None, 30),
    ("Wild Flora", "Manteiga Ghee", "Pote de vidro", "600g", None, 65),
    ("Wild Flora", "Kefir de Leite", "Pote de vidro", "240g", None, 16),
    ("Wild Flora", "Kefir de Leite", "Pote de vidro", "600g", None, 34),
    ("Wild Flora", "Kombucha", "Pet", "280ml", None, 13),
    ("Wild Flora", "Kombucha", "Pet", "500ml", None, 18),
    ("Wild Flora", "Caldo de Osso", "Pote de vidro", "240ml", None, 35),
    ("Wild Flora", "Caldo de Osso", "Pote de vidro", "600ml", None, 65),
    ("Gnocchi do Danilão", "Gnocchi", "Pote plástico", "500g", None, 35),
]


def _extras_defs() -> List[ProdutoDef]:
    from collections import Counter
    mult = Counter(_n(b) for (_o, b, _u, _e, _c, _s) in _EXTRAS)
    out = []
    for origem, base, un, espec, entrada, saida in _EXTRAS:
        varia = mult[_n(base)] > 1
        nome = f"{base} {espec}" if varia else base
        unidade = "BANDEJA" if un.strip().lower().startswith("bandeja") else "UNIDADE"
        out.append(ProdutoDef(
            nome_canonico=nome,
            aliases=[],
            categoria="PARCEIRO_LOCAL",
            unidade_venda=unidade,
            peso_fracao_g=None,
            preco_venda=Decimal(str(saida)),
            custo=Decimal(str(entrada)) if entrada is not None else None,
            tipo_precificacao="COMISSAO",
            disponivel=True,
            base_nome=base,
            especificacao=espec,
            origem=origem,
        ))
    return out


def _n(s: str) -> str:
    import unicodedata
    s = "".join(c for c in unicodedata.normalize("NFD", s.lower())
                if unicodedata.category(c) != "Mn")
    return " ".join(s.split())


def _parse_unit(col: str) -> Tuple[str, Optional[int]]:
    u = col.strip().lower()
    if u == "kg":
        return "KG", None
    if u.startswith("maç") or u == "maco":
        return "MACO", None
    if u.startswith("un"):
        return "UNIDADE", None
    if u.startswith("bandeja"):
        return "BANDEJA", None
    m = re.match(r"(\d+)\s*g", u)
    if m:
        return "FRACAO", int(m.group(1))
    return "UNIDADE", None


def catalogo_seed() -> List[ProdutoDef]:
    produtos = []
    for nome, ucol, custo, venda in _TABELA:
        unidade, peso = _parse_unit(ucol)
        produtos.append(ProdutoDef(
            nome_canonico=nome,
            aliases=_ALIASES.get(nome, []),
            categoria="PERECIVEL",
            unidade_venda=unidade,
            peso_fracao_g=peso,
            preco_venda=Decimal(str(venda)),
            custo=Decimal(str(custo)),
            tipo_precificacao="MARKUP",
            disponivel=nome not in _INDISPONIVEIS_CICLO,
            base_nome=nome,
        ))
    produtos.extend(_extras_defs())
    return produtos


# Pontos de referência / rotas (exemplo, no formato que o Eduardo já usa).
# localidade, nome, aliases (nome popular <-> nome do Maps), ordem na rota
_ROTAS = [
    ("JIJOCA", "Condomínio Conduru 1", ["conduru 1", "condominio conduru"], 1),
    ("JIJOCA", "Condomínio Conduru 2", ["conduru 2"], 2),
    ("JERI", "Rota Praia", ["beira mar", "orla"], 1),
    ("JERI", "Centro de Jeri", ["vila", "centro"], 2),
    ("BARRINHA", "Rota Barrinha", ["barrinha centro"], 1),
    ("ACARAU", "IFCE Acaraú", ["instituto federal", "ifce"], 1),
]

# Cadastro de clientes (Q9). nome, localidade, prioridade, rota, complemento, pin, tipo
_CLIENTES = [
    ("Christina", "JIJOCA", False, "Condomínio Conduru 1", "Casa 12, portão verde",
     "https://maps.google.com/?q=-2.7965,-40.5095", "ENTREGA"),
    ("Adriano", "JERI", False, "Rota Praia", "Quiosque azul na beira, perto do posto 3",
     "8F2X+9X Jijoca", "ENTREGA"),
    ("Elaine", "BARRINHA", True, "Rota Barrinha", "Ao lado da padaria do João",
     "", "RETIRADA"),
    ("Professora IFCE", "ACARAU", False, "IFCE Acaraú", "Retirar na portaria do campus",
     "", "RETIRADA"),
]


def clientes_seed() -> List[ClienteDef]:
    # usado pelo parser (só precisa de nome/localidade/prioridade)
    return [ClienteDef(nome=c[0], localidade=c[1], prioridade=c[2]) for c in _CLIENTES]


def rotas_seed():
    return [
        {"localidade": loc, "nome": nome, "aliases": aliases, "ordem": ordem}
        for (loc, nome, aliases, ordem) in _ROTAS
    ]


def clientes_cadastro_seed():
    return [
        {"nome": n, "localidade": loc, "prioridade": p, "rota": rota,
         "complemento": compl, "pin": pin, "tipo": tipo}
        for (n, loc, p, rota, compl, pin, tipo) in _CLIENTES
    ]
