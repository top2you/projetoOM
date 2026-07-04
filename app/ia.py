"""Normalização por IA das linhas que o parser marcou pendente — FASE 3b.

Guarda-corpo central: a IA NUNCA inventa produto nem preço. Ela recebe só a linha
problemática e a lista de produtos do catálogo real, e só pode:
  - RESOLVIDO: apontar 1 produto canônico que EXISTE no catálogo, ou
  - PERGUNTAR: devolver uma pergunta curta pro cliente, ou
  - SEM_SUGESTAO: desistir (fica a pendência de hoje).
Toda resposta é validada contra o catálogo antes de sair; um "produto_sugerido" que
não bate com nenhum canônico vira SEM_SUGESTAO. O cálculo (quantidade, preço) segue
100% no parser determinístico — a IA só resolve o casamento do NOME.

A IA fica atrás da porta `Normalizador` (Protocol), então serviços e testes não
dependem da API. `NormalizadorClaude` é a implementação real (Anthropic); o parser e
os testes usam `NormalizadorFake`, determinístico.
"""
from __future__ import annotations

from typing import List, Optional, Protocol

from pydantic import BaseModel

from .config import settings
from .parser import ProdutoDef, _Catalogo, norm

# tipos de resposta da IA
RESOLVIDO = "RESOLVIDO"
PERGUNTAR = "PERGUNTAR"
SEM_SUGESTAO = "SEM_SUGESTAO"


class SugestaoIA(BaseModel):
    tipo: str = SEM_SUGESTAO                     # RESOLVIDO | PERGUNTAR | SEM_SUGESTAO
    produto_sugerido: Optional[str] = None       # canônico validado (só em RESOLVIDO)
    pergunta_cliente: Optional[str] = None        # texto curto (só em PERGUNTAR)
    raciocinio: str = ""

    def as_dict(self) -> dict:
        return self.model_dump()


class Normalizador(Protocol):
    def sugerir(self, linha: str, catalogo: List[ProdutoDef]) -> SugestaoIA:
        """Recebe a linha crua do pedido e o catálogo; devolve uma sugestão validada."""
        ...


# --------------------------------------------------------------------------- #
# Validação: garante que o produto sugerido existe mesmo no catálogo
# --------------------------------------------------------------------------- #
def _validar(sug: SugestaoIA, catalogo: List[ProdutoDef]) -> SugestaoIA:
    """Rebaixa para SEM_SUGESTAO qualquer RESOLVIDO cujo produto não exista no catálogo.
    Reaproveita o resolvedor do parser (apelidos, cabeça+subconjunto), então 'cenoura'
    ou até um leve typo do próprio modelo ainda casa com o canônico verdadeiro."""
    if sug.tipo == RESOLVIDO:
        if not sug.produto_sugerido:
            return SugestaoIA(tipo=SEM_SUGESTAO, raciocinio=sug.raciocinio)
        cat = _Catalogo(catalogo)
        prod, _ = cat.resolve(sug.produto_sugerido)
        if prod is None:
            # a IA sugeriu algo que não existe no catálogo -> descarta, não arrisca.
            return SugestaoIA(tipo=SEM_SUGESTAO,
                              raciocinio=f"(descartado: '{sug.produto_sugerido}' fora do catálogo) "
                                         + sug.raciocinio)
        sug.produto_sugerido = prod.nome_canonico  # normaliza para o canônico exato
    return sug


# --------------------------------------------------------------------------- #
# Fake determinístico (testes e ambiente sem chave)
# --------------------------------------------------------------------------- #
class NormalizadorFake:
    """Sem rede: tenta o próprio resolvedor do catálogo e um mapa curto de typos comuns.
    Serve de rede de segurança quando a IA está desligada e de duplo determinístico nos testes."""

    _TYPOS = {
        "cenoras": "cenoura", "cenora": "cenoura", "batara doce": "batata doce",
        "mirango": "morango", "brocoli": "brócolis", "brocolis": "brócolis",
        "abobora": "abóbora", "alfasse": "alface",
    }

    def sugerir(self, linha: str, catalogo: List[ProdutoDef]) -> SugestaoIA:
        cat = _Catalogo(catalogo)
        n = norm(linha)
        prod, _ = cat.resolve(linha)
        if prod is None:
            for errado, certo in self._TYPOS.items():
                if errado in n:
                    prod, _ = cat.resolve(certo)
                    if prod:
                        break
        if prod is not None:
            return _validar(SugestaoIA(tipo=RESOLVIDO, produto_sugerido=prod.nome_canonico,
                                       raciocinio="casamento direto/typo"), catalogo)
        return SugestaoIA(tipo=SEM_SUGESTAO, raciocinio="sem correspondência no catálogo")


# --------------------------------------------------------------------------- #
# Implementação real (Anthropic) — só ativa se houver ANTHROPIC_API_KEY
# --------------------------------------------------------------------------- #
_SCHEMA = {
    "type": "object",
    "properties": {
        "tipo": {"type": "string", "enum": [RESOLVIDO, PERGUNTAR, SEM_SUGESTAO]},
        "produto_sugerido": {"type": "string",
                             "description": "nome canônico EXATO do catálogo; vazio se não for RESOLVIDO"},
        "pergunta_cliente": {"type": "string",
                             "description": "pergunta curta ao cliente; vazio se não for PERGUNTAR"},
        "raciocinio": {"type": "string"},
    },
    "required": ["tipo", "produto_sugerido", "pergunta_cliente", "raciocinio"],
    "additionalProperties": False,
}

_INSTRUCOES = (
    "Você normaliza um item de pedido de hortifruti de um coletivo de compras no Ceará. "
    "O item abaixo não foi reconhecido automaticamente (typo, abreviação ou descrição vaga). "
    "Escolha UMA opção, sempre restrita à lista de produtos fornecida:\n"
    "- RESOLVIDO: se tiver alta confiança de qual produto da lista o cliente quis dizer. "
    "Copie o nome EXATAMENTE como está na lista em 'produto_sugerido'. NUNCA invente um produto "
    "que não esteja na lista; se o mais próximo ainda for duvidoso, não use RESOLVIDO.\n"
    "- PERGUNTAR: se for ambíguo entre poucas opções ou faltar informação. Escreva uma pergunta "
    "curta e amigável em português para o cliente em 'pergunta_cliente'.\n"
    "- SEM_SUGESTAO: se não houver nada plausível na lista.\n"
    "Você resolve apenas o NOME do produto. Não fale de quantidade nem de preço. "
    "Preencha com string vazia os campos que não usar."
)


class NormalizadorClaude:
    """Chama a Anthropic Messages API com Structured Outputs. Import preguiçoso do SDK
    para o app rodar sem a dependência instalada quando a IA estiver desligada."""

    def __init__(self, modelo: Optional[str] = None):
        self.modelo = modelo or settings.IA_MODELO
        self._client = None

    def _cliente(self):
        if self._client is None:
            import anthropic  # import tardio: só quando a IA é de fato usada
            self._client = anthropic.Anthropic()  # lê ANTHROPIC_API_KEY do ambiente
        return self._client

    def _lista_catalogo(self, catalogo: List[ProdutoDef]) -> str:
        vistos, linhas = set(), []
        for p in catalogo:
            if p.nome_canonico not in vistos:
                vistos.add(p.nome_canonico)
                linhas.append(f"- {p.nome_canonico}")
        return "\n".join(linhas)

    def sugerir(self, linha: str, catalogo: List[ProdutoDef]) -> SugestaoIA:
        try:
            client = self._cliente()
            prompt = (f"{_INSTRUCOES}\n\nProdutos disponíveis:\n{self._lista_catalogo(catalogo)}\n\n"
                      f"Item do cliente: «{linha}»")
            resp = client.messages.create(
                model=self.modelo,
                max_tokens=1024,
                output_config={"format": {"type": "json_schema", "schema": _SCHEMA}},
                messages=[{"role": "user", "content": prompt}],
            )
            import json
            texto = next(b.text for b in resp.content if b.type == "text")
            dados = json.loads(texto)
            sug = SugestaoIA(
                tipo=dados.get("tipo", SEM_SUGESTAO),
                produto_sugerido=(dados.get("produto_sugerido") or None),
                pergunta_cliente=(dados.get("pergunta_cliente") or None),
                raciocinio=dados.get("raciocinio", ""),
            )
        except Exception as e:  # rede/SDK/chave: nunca derruba o fluxo, só não sugere
            return SugestaoIA(tipo=SEM_SUGESTAO, raciocinio=f"(IA indisponível: {e})")
        return _validar(sug, catalogo)


def normalizador_padrao() -> Normalizador:
    """A implementação a usar em produção: Claude se houver chave, senão o Fake."""
    return NormalizadorClaude() if settings.IA_LIGADA else NormalizadorFake()
